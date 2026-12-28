"""The parts of the Codeforces API responses that we use. Pydantic ignores all other fields,
so personal details such as names and email addresses are never kept."""

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


class ApiModel(BaseModel):
    # The API uses camelCase names (maxRating); our code uses snake_case (max_rating).
    model_config = ConfigDict(alias_generator=to_camel)


class ApiRatedUser(ApiModel):
    handle: str
    rating: int
    max_rating: int


class ApiProblem(ApiModel):
    contest_id: int | None = None
    index: str
    name: str
    rating: int | None = None
    tags: list[str] = []


class ApiProblemStatistics(ApiModel):
    contest_id: int | None = None
    index: str
    solved_count: int


class ApiProblemset(ApiModel):
    problems: list[ApiProblem]
    problem_statistics: list[ApiProblemStatistics]


class ApiMember(ApiModel):
    handle: str


class ApiParty(ApiModel):
    members: list[ApiMember]
    participant_type: str
    team_id: int | None = None

    @property
    def is_team(self) -> bool:
        return self.team_id is not None or len(self.members) > 1


class ApiSubmission(ApiModel):
    id: int
    creation_time_seconds: int
    problem: ApiProblem
    author: ApiParty
    programming_language: str
    verdict: str | None = None
    passed_test_count: int
    time_consumed_millis: int
    memory_consumed_bytes: int


class ApiRatingChange(ApiModel):
    contest_id: int
    rating_update_time_seconds: int
    old_rating: int
    new_rating: int
