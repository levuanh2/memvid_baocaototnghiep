# V7 collection count test double

Adding a real count to an existing API can expose incomplete test doubles. Keep each route's mocked repository surface in sync with its production calls. The regression is `test_liet_ke_bo_suu_tap`, run with no test database; it verifies that the response remains successful after the archived count was added.

For review spacing, a mutable last-key field cannot preserve the result of every accepted request. The V7 schedule uses a user-scoped receipt table with a unique key, which makes later retries return their original response and prevents another item from reusing that key.
