# 4. A fact needs trusted evidence

**Decision.** Every claim is a verified fact, an assumption or insufficient evidence. Code checks the
label after the assessment, whoever wrote it.

**Rules.** A fact must cite evidence that belongs to the case, and at least one cited item must be a
trusted record. If not, it becomes an assumption, and the trace says why. Postgres also refuses a
fact without a citation.

**What this does not catch.** The check proves that a source exists and is trusted. It does not prove
that the source says what the claim says. With rules this cannot go wrong, because each fact is the
tool's own summary. A language model can misread its source, so that version needs a second check.

**Only a human verdict counts as confirmed fraud.** The Worker's own suspicions are never evidence
for the next case, or one wrong guess would spread through a whole network of customers.
