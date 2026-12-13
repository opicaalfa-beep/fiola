# Memory

Fiola stores project memory in `<project>/.fiola/memory.sqlite3` and global memory in `~/.fiola/memory.sqlite3` (on Windows, the current user's home directory). Records have category, source, confidence, and timestamps. Categories can represent preferences, design decisions, technical choices, research, agent notes, and lessons.

```powershell
fiola memory add "Use the existing spacing scale" --category design
fiola memory search "spacing"
fiola memory update 1 "Use the existing spacing scale and document exceptions"
fiola memory export backup.json
fiola memory import backup.json
fiola memory --scope global add "Prefer keyboard accessible controls" --category preferences
```

Memory updates retain the previous record in a version table. Search uses local text matching with a small lexical relevance sort; it does not use embeddings. Agent prompts receive a small number of relevant project/global records. MCP also offers a preference-oriented lookup. Global memory can be disabled in Fiola configuration for consuming code paths that honor that setting.

Secret scrubbing recognizes common credential patterns but is best-effort. Do not put credentials in memory. Export files are plaintext JSON; store backups securely. Import merges records through the same scrubbed write path.
