// Functions that both games use. base.html loads this file before the
// script of each game.

// Show at most this many names in the dropdown.
const MAX_MENU_ITEMS = 100;

// Read the saved progress for the game with this date and game ID from
// localStorage. Returns null if there is none. The game ID changes if
// the target of the day is replaced. Then the saved guesses are for the
// old target.
function loadProgress( storageKey, gameDate, gameId ) {
	try {
		const progress = JSON.parse( localStorage.getItem( storageKey ) );
		if ( progress && progress.date === gameDate && progress.gameId === gameId ) {
			return progress;
		}
	} catch ( error ) {
		// Some browsers block localStorage. The game still works, but a
		// page reload starts it again.
	}
	return null;
}

function saveProgress( storageKey, progress ) {
	try {
		localStorage.setItem( storageKey, JSON.stringify( progress ) );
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

// Return the dropdown items for the text that the player typed: the
// admin names that contain the text, except names already guessed.
function findMenuItems( adminNames, typedText, guessedNames ) {
	const searchText = typedText.trim().toLowerCase();
	if ( searchText === '' ) {
		return [];
	}
	return adminNames
		.filter( ( name ) => name.toLowerCase().includes( searchText ) )
		.filter( ( name ) => !guessedNames.includes( name ) )
		.slice( 0, MAX_MENU_ITEMS )
		.map( ( name ) => ( { value: name, label: name } ) );
}
