# 10. Similar cases are found with our own numbers, in Postgres

**Decision.** A case becomes a list of eleven numbers computed from records. pgvector compares them,
inside the same database, without an index. ([How it works](../precedents.md))

**Why not text embeddings?** They would let a customer's words choose the precedents. They would also need
a model to be running, and nobody could explain why two cases are close.

**Why not a separate vector database?** The search has to respect the state of a case: only closed ones, and
not after someone reopens it. In one database that is a join. In two it is a synchronisation problem.

**Why no index?** An exact comparison with every case takes milliseconds for tens of thousands of cases.
Approximate search would make results harder to repeat, for speed that is not needed.

**Cost.** The scale of each number was chosen by hand. If the numbers change, old vectors no longer fit and
have to be computed again. The Postgres image had to change to one that contains pgvector.
