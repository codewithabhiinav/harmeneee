"""User permission prompting for side-effecting tool calls."""


class PermissionManager:
    """Manages interactive approval prompts and `--yes` auto-approval."""

    def __init__(self, auto_approve: bool = False) -> None:
        self.auto_approve = auto_approve

    def ask(self, question: str) -> bool:
        """
        Ask the user for confirmation (`[y/N]`).

        Returns True only for 'y' or 'yes' (case-insensitive) or when `--yes` is set.
        Returns False on any other input or EOF.
        """
        if self.auto_approve:
            return True
        try:
            answer = input(f"{question} [y/N] ")
        except (EOFError, KeyboardInterrupt):
            return False
        return answer.strip().lower() in ("y", "yes")
