## The left end of X-Forwarded-For belongs to the client (V9.6, 2026-12-06)

Every proxy appends; nobody strips. Read the list from the right, and only past hops you trust
by their network address. A test that "changes IP" by setting the header is testing the bug.
