// The user page game. It uses Vue and Codex, which base.html loads as
// the global variables "Vue" and "codex", and the functions in common.js.

const { createApp } = Vue;
const { CdxButton, CdxLookup, CdxMessage } = codex;

// The key for this game's data in the browser's localStorage. It is
// different from the classic game, so the two games do not mix.
const STORAGE_KEY = 'adminguessr-userpage-progress';

createApp( {
	template: '#game-template',
	components: { CdxButton, CdxLookup, CdxMessage },

	data() {
		return {
			adminNames: [],
			gameDate: null,
			gameId: null,
			maxGuesses: 0,
			updated: null,
			// The address of the user page, for the <iframe>.
			pageUrl: null,
			// One entry for each guess, as returned by /api/userpage/guess.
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
		// The name of today's admin, after the game ends.
		answerName() {
			if ( this.status === 'won' ) {
				return this.guesses[ this.guesses.length - 1 ].name;
			}
			return this.answer ? this.answer.name : null;
		},

		userPageUrl() {
			return 'https://en.wikipedia.org/wiki/User:' + encodeURIComponent( this.answerName.replace( / /g, '_' ) );
		},

		// A text that the player can share: one square for each guess,
		// but not the names. A win with the last chance has one more
		// guess than maxGuesses, e.g. "6/5".
		shareText() {
			const score = this.status === 'won' ? this.guesses.length : 'X';
			const squares = this.guesses.map( ( guess ) => ( guess.correct ? '🟩' : '🟥' ) ).join( '' );
			return [
				`Adminguessr user page ${ this.gameDate } ${ score }/${ this.maxGuesses }`,
				squares,
				// The address of this page, without any "?" or "#" part.
				window.location.origin + window.location.pathname
			].join( '\n' );
		}
	},

	async mounted() {
		try {
			const adminList = await fetchJson( 'api/userpage/admins' );
			this.adminNames = adminList.admins;
			this.gameDate = adminList.date;
			this.gameId = adminList.game_id;
			this.maxGuesses = adminList.max_guesses;
			this.updated = new Date( adminList.updated ).toUTCString();
		} catch ( error ) {
			this.errorMessage = error.message;
			return;
		}
		this.pageUrl = 'api/userpage/page?' + this.gameParams();

		const progress = loadProgress( STORAGE_KEY, this.gameDate, this.gameId );
		if ( progress ) {
			this.guesses = progress.guesses;
			this.status = progress.status;
			this.answer = progress.answer;
			this.lastChanceOptions = progress.lastChanceOptions;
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
					const lastChance = await fetchJson( 'api/userpage/last-chance?' + lastChanceParams );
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
					this.answer = await fetchJson( 'api/userpage/answer?' + this.gameParams() );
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
			const guessResult = await fetchJson( 'api/userpage/guess', {
				method: 'POST',
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify( {
					date: this.gameDate,
					game_id: this.gameId,
					name: name
				} )
			} );
			this.guesses.push( guessResult );
			return guessResult;
		},

		// The URL parameters that tell the API which game this is.
		gameParams() {
			return new URLSearchParams( { date: this.gameDate, game_id: this.gameId } );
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
		}
	}
} ).mount( '#app' );
