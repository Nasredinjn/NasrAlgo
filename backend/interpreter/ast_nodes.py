from dataclasses import dataclass, field
from typing import Any

@dataclass
class Node: line: int
@dataclass
class Program(Node):
    name: str; declarations: dict[str, str]; body: list[Any]; constants: dict[str, str] = field(default_factory=dict)
@dataclass
class Assignment(Node): name: str; expression: str
@dataclass
class Write(Node): expressions: list[str]
@dataclass
class Read(Node): names: list[str]
@dataclass
class If(Node): condition: str; yes: list[Any]; no: list[Any] = field(default_factory=list)
@dataclass
class For(Node): name: str; start: str; end: str; step: str; body: list[Any]
@dataclass
class While(Node): condition: str; body: list[Any]
@dataclass
class Repeat(Node): body: list[Any]; condition: str
