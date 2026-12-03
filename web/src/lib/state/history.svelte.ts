// Lets the history list know that a session changed (deleted, audio removed).
class History {
	version = $state(0);
	changed() {
		this.version++;
	}
}

export const history = new History();
