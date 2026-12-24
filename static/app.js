// The classic game. It uses Vue and Codex, which base.html loads as the
// global variables "Vue" and "codex", and the functions in common.js.

const { createApp } = Vue;
const { CdxButton, CdxLookup, CdxMessage, CdxTooltip } = codex;

// The key for this game's data in the browser's localStorage.
const STORAGE_KEY = 'adminguessr-progress';

// The arrow and the text for each hint that the API can send.
const HINTS = {
	higher: { arrow: '↑', text: 'The answer is higher' },
	lower: { arrow: '↓', text: 'The answer is lower' },
	later: { arrow: '→', text: 'The answer is later' },
	earlier: { arrow: '←', text: 'The answer is earlier' }
};

// The squares that show each facet result in the share text.
const SHARE_SQUARES = { match: '🟩', partial: '🟨', miss: '🟥' };

createApp( {
	template: '#game-template',
	components: { CdxButton, CdxLookup, CdxMessage },
	// Use it in the template as v-tooltip="text".
	directives: { tooltip: CdxTooltip },

	data() {
		return {
			adminNames: [],
			gameDate: null,
			gameId: null,
			maxGuesses: 0,
			updated: null,
			// One entry for each guess, as returned by /api/guess.
			guesses: [],
			// 'playing', 'last-chance', 'won' or 'lost'.
			status: 'playing',
			// The names that the player can choose from in the last chance.
			lastChanceOptions: [],
			// True while the page sends a guess and waits for the result.
			// The player cannot guess again until it comes back, so a slow
			// connection does not send the same guess two times.
			isSendingGuess: false,
			// Today's admin, after the player runs out of guesses.
			answer: null,
			selectedName: null,
			inputValue: '',
			menuItems: [],
			errorMessage: null,
			// True for a short time after the player copies the share text.
			shareTextCopied: false
		};
	},

	computed: {
		// How many admins fit the clues so far, from the newest guess.
		// Null before the first guess. It is also null for guesses that
		// were saved before the game had this feature.
		possibleAdmins() {
			if ( this.guesses.length === 0 ) {
				return null;
			}
			return this.guesses[ this.guesses.length - 1 ].possible_admins ?? null;
		},

		// The rows of the results table, newest first: the answer if the
		// player lost, then the guesses.
		tableRows() {
			const rows = this.guesses.slice().reverse();
			if ( this.answer ) {
				rows.unshift( { ...this.answer, isAnswer: true } );
			}
			return rows;
		},

		// A text that the player can share. It shows the result of each
		// guess as coloured squares, but not the names. A win with the
		// last chance has one more guess than maxGuesses, e.g. "11/10".
		shareText() {
			const score = this.status === 'won' ? this.guesses.length : 'X';
			const lines = [ `Adminguessr ${ this.gameDate } ${ score }/${ this.maxGuesses }` ];
			for ( const guess of this.guesses ) {
				lines.push( guess.facets.map( ( facet ) => SHARE_SQUARES[ facet.result ] ).join( '' ) );
			}
			// The address of this page, without any "?" or "#" part.
			lines.push( window.location.origin + window.location.pathname );
			return lines.join( '\n' );
		},

		// The facets for the summary row: what the player knows from all
		// guesses so far. The API sends them with each guess. Guesses that
		// were saved before the game had this feature do not have them.
		summaryFacets() {
			if ( this.guesses.length === 0 ) {
				return [];
			}
			return this.guesses[ this.guesses.length - 1 ].summary || [];
		}
	},

	async mounted() {
		try {
			const adminList = await fetchJson( 'api/admins' );
			this.adminNames = adminList.admins;
			this.gameDate = adminList.date;
			this.gameId = adminList.game_id;
			this.maxGuesses = adminList.max_guesses;
			this.updated = new Date( adminList.updated ).toUTCString();
		} catch ( error ) {
			this.errorMessage = error.message;
			return;
		}

		const progress = loadProgress( STORAGE_KEY, this.gameDate, this.gameId );
		if ( progress ) {
			this.guesses = progress.guesses;
			this.status = progress.status;
			this.answer = progress.answer;
			// Progress from before the last chance was added does not have this.
			this.lastChanceOptions = progress.lastChanceOptions || [];
		}
	},

	methods: {
		// Update the dropdown when the player types.
		onInput( value ) {
			const guessedNames = this.guesses.map( ( guess ) => guess.name );
			this.menuItems = findMenuItems( this.adminNames, value, guessedNames );
		},

		async submitGuess() {
			if ( !this.selectedName || this.isSendingGuess ) {
				return;
			}
			this.errorMessage = null;
			this.isSendingGuess = true;

			try {
				const guessResult = await this.sendGuess( this.selectedName );
				if ( guessResult.correct ) {
					this.status = 'won';
				} else if ( this.guesses.length >= this.maxGuesses ) {
					// Out of guesses: give the player one last chance.
					const lastChanceParams = this.gameParams();
					for ( const guess of this.guesses ) {
						lastChanceParams.append( 'guessed', guess.name );
					}
					const lastChance = await fetchJson( 'api/last-chance?' + lastChanceParams );
					this.lastChanceOptions = lastChance.options;
					this.status = 'last-chance';
				}
			} catch ( error ) {
				this.errorMessage = error.message;
				return;
			} finally {
				this.isSendingGuess = false;
			}

			this.selectedName = null;
			this.inputValue = '';
			this.menuItems = [];
			this.saveCurrentProgress();
		},

		// The player chooses one of the names in the last chance.
		async chooseLastChance( name ) {
			if ( this.isSendingGuess ) {
				return;
			}
			this.errorMessage = null;
			this.isSendingGuess = true;
			try {
				const guessResult = await this.sendGuess( name );
				if ( guessResult.correct ) {
					this.status = 'won';
				} else {
					this.status = 'lost';
					this.answer = await fetchJson( 'api/answer?' + this.gameParams() );
				}
			} catch ( error ) {
				this.errorMessage = error.message;
				return;
			} finally {
				this.isSendingGuess = false;
			}
			this.saveCurrentProgress();
		},

		// Send a guess to the API and add the result to the guesses.
		async sendGuess( name ) {
			if ( this.guesses.some( ( guess ) => guess.name === name ) ) {
				throw new Error( 'You already guessed ' + name + '.' );
			}
			const guessResult = await fetchJson( 'api/guess', {
				method: 'POST',
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify( {
					date: this.gameDate,
					game_id: this.gameId,
					name: name,
					earlier_guesses: this.guesses.map( ( guess ) => guess.name )
				} )
			} );
			this.guesses.push( guessResult );
			return guessResult;
		},

		// The URL parameters that tell the API which game this is.
		gameParams() {
			const params = new URLSearchParams( { date: this.gameDate } );
			// Targets from before game IDs were added do not have one.
			if ( this.gameId !== null ) {
				params.set( 'game_id', this.gameId );
			}
			return params;
		},

		saveCurrentProgress() {
			saveProgress( STORAGE_KEY, {
				date: this.gameDate,
				gameId: this.gameId,
				guesses: this.guesses,
				status: this.status,
				lastChanceOptions: this.lastChanceOptions,
				answer: this.answer
			} );
		},

		async copyShareText() {
			try {
				await navigator.clipboard.writeText( this.shareText );
			} catch ( error ) {
				// Some browsers do not allow this. The player can still
				// select and copy the text on the page.
				this.errorMessage = 'Could not copy the text. Select it and copy it yourself.';
				return;
			}
			this.shareTextCopied = true;
			setTimeout( () => {
				this.shareTextCopied = false;
			}, 2000 );
		},

		// Lists, such as user groups, are shown as text separated by commas.
		formatValue( value ) {
			if ( Array.isArray( value ) ) {
				return value.length > 0 ? value.join( ', ' ) : 'None';
			}
			return value;
		},

		hintArrow( hint ) {
			return HINTS[ hint ].arrow;
		},

		hintText( hint ) {
			return HINTS[ hint ].text;
		},

		// Text for screen readers, because they cannot see the colours.
		resultText( facet ) {
			const resultTexts = {
				match: 'match',
				partial: 'partial match',
				miss: 'no match',
				unknown: 'not found yet'
			};
			let text = resultTexts[ facet.result ];
			if ( facet.hint ) {
				text += ', ' + this.hintText( facet.hint ).toLowerCase();
			}
			return text;
		}
	}
} ).mount( '#app' );
