# Local vault monitoring

The Spanish Obsidian notes are curated project knowledge. They are not a full chat archive and do not update themselves when code changes. `scripts/Sync-VaultStatus.ps1` reads the Spanish `Repository Status Template.md` from the vault project folder and writes **only** the generated `Repository Status.md` page there. It does not edit `Project.md`, investigations, decisions, or any unrelated vault file.

The repository and Spanish notes were placed in the requested Windows directories on 2026-10-03. The script can be invoked after relevant Git work or scheduled by the owner's preferred local mechanism. Its default paths match those directories. It refuses to run if the repository, vault project folder, or Spanish template is absent. Scheduling is not installed by this repository, and a generated Git-status note is not a substitute for updating reviewed decisions and current state.

For context in future Codex work, open the local repository as the **primary** project folder and add the Obsidian vault as a **secondary** folder in Edit project. Move this conversation into the project in the UI. The repository `AGENTS.md` points to its English research documents; the vault contains Spanish originals and `Current State.md`. This relationship is logical and explicit even before any automation is enabled.
