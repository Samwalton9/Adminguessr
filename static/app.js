// The game page. It uses Vue and Codex, which index.html loads as the
// global variables "Vue" and "codex".

const { createApp } = Vue;
const { CdxButton, CdxLookup, CdxMessage, CdxTooltip } = codex;

// The key for this game's data in the browser's localStorage.
const STORAGE_KEY = 'adminguessr-progress';

// Show at most this many names in the dropdown.
const MAX_MENU_ITEMS = 100;

// The arrow and the text for each hint that the API can send.
const HINTS = {
	higher: { arrow: '↑', text: 'The answer is higher' },
	lower: { arrow: '↓', text: 'The answer is lower' },
	later: { arrow: '→', text: 'The answer is later' },
	earlier: { arrow: '←', text: 'The answer is earlier' }
};

// The squares that show each facet result in the share text.
const SHARE_SQUARES = { match: '🟩', partial: '🟨', miss: '🟥' };

// Read the saved progress for the game with this date and game ID.
// Returns null if there is none. The game ID changes if the target of
// the day is replaced. Then the saved guesses are for the old target.
function loadProgress( gameDate, gameId ) {
	try {
		const progress = JSON.parse( localStorage.getItem( STORAGE_KEY ) );
		if ( progress && progress.date === gameDate && progress.gameId === gameId ) {
			return progress;
		}
	} catch ( error ) {
		// Some browsers block localStorage. The game still works, but a
		// page reload starts it again.
	}
	return null;
}

function saveProgress( progress ) {
	try {
		localStorage.setItem( STORAGE_KEY, JSON.stringify( progress ) );
	} catch ( error ) {
		// See loadProgress().
	}
}

// Fetch a URL from this tool's API and return the decoded JSON.
// If the API returns an error, throw it as an Error.
async function fetchJson( url, options ) {
	const response = await fetch( url, options );
	const responseJson = await response.json();
	if ( !response.ok ) {
		throw new Error( responseJson.error || 'Something went wrong. Try again.' );
	}
	return responseJson;
}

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
			// True while the page sends the last-chance choice, so the
			// player cannot choose two names.
			isSendingLastChance: false,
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

		// The facets for the summary table. If any guess matched a facet,
		// show that guess's value. If not, show "?".
		knownFacets() {
			if ( this.guesses.length === 0 ) {
				return [];
			}
			return this.guesses[ 0 ].facets.map( ( facet, index ) => {
				const matchingGuess = this.guesses.find(
					( guess ) => guess.facets[ index ].result === 'match'
				);
				if ( matchingGuess ) {
					return matchingGuess.facets[ index ];
				}
				return { label: facet.label, description: facet.description, value: '?', result: 'unknown' };
			} );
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

		const progress = loadProgress( this.gameDate, this.gameId );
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
			const searchText = value.trim().toLowerCase();
			if ( searchText === '' ) {
				this.menuItems = [];
				return;
			}
			const guessedNames = this.guesses.map( ( guess ) => guess.name );
			this.menuItems = this.adminNames
				.filter( ( name ) => name.toLowerCase().includes( searchText ) )
				.filter( ( name ) => !guessedNames.includes( name ) )
				.slice( 0, MAX_MENU_ITEMS )
				.map( ( name ) => ( { value: name, label: name } ) );
		},

		async submitGuess() {
			if ( !this.selectedName ) {
				return;
			}
			this.errorMessage = null;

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
			}

			this.selectedName = null;
			this.inputValue = '';
			this.menuItems = [];
			this.saveCurrentProgress();
		},

		// The player chooses one of the names in the last chance.
		async chooseLastChance( name ) {
			this.errorMessage = null;
			this.isSendingLastChance = true;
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
				this.isSendingLastChance = false;
			}
			this.saveCurrentProgress();
		},

		// Send a guess to the API and add the result to the guesses.
		async sendGuess( name ) {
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
			saveProgress( {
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
