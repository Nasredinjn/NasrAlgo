from dataclasses import dataclass

@dataclass
class AlgoError(Exception):
    category: str
    message: str
    line: int = 0
    column: int = 0
    def __str__(self):
        position = f"Ligne {self.line}" if self.line else ""
        return f"Erreur {self.category} — {position}\n{self.message}"
