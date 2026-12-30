# session-arcs

## backlog

<!-- arc:backlog -->
- [ ] ARCS-1 **One small shared package for the code both installers hold** — after T-245 (AB-D46 (4)): the marked block in a rules file, backups that never overwrite, the comparison, the dry run and the report exist twice, in `overlays/lib/` and in `sessiontracking/install/`. Extract them to a package of its own that each depends on, starting with backups and comparison; decide there whether the overlay installer itself becomes installable from GitHub.
<!-- /arc:backlog -->
