"""How a problem looks in our answers."""

from urllib.parse import quote

from pydantic import BaseModel

from app.models import Problem


class ProblemResponse(BaseModel):
    key: str  # for example "4-A"
    name: str
    rating: int | None
    tags: list[str]
    url: str


def problem_response(problem: Problem) -> ProblemResponse:
    return ProblemResponse(
        key=f"{problem.contest_id}-{problem.index}",
        name=problem.name,
        rating=problem.rating,
        tags=[tag for tag in problem.tags if not tag.startswith("*")],
        url=f"https://codeforces.com/problemset/problem/{problem.contest_id}/{quote(problem.index)}",
    )
