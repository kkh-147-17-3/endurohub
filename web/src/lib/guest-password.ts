/** Earlier versions kept guest passwords as plain text in the browser. */
export function forgetGuestPasswords(): void {
	try {
		localStorage.removeItem('postPassword');
		localStorage.removeItem('commentPassword');
	} catch { /* Storage is optional. */ }
}
