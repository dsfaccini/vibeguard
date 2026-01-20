# Question 1: Should the review skill use subagents?

## Trade-offs

### Single agent (current approach)
- Simpler, less overhead
- Can see patterns across files (e.g., consistent violations)
- Good for typical PR sizes (1-10 files)

### Multiple subagents
- Parallelizes review for large changesets
- Each subagent reviews a subset of files
- More tokens/cost, coordination overhead

## Decision

Keep it single agent. The Explore agent is already fast, and most reviews are <10 files. For huge changesets, the user can run it multiple times on subsets.

Could add a note like "For changesets >15 files, consider reviewing in batches" if needed.
