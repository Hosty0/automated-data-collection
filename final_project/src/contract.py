from pydantic import BaseModel, Field, model_validator


class Team(BaseModel):
    team_id: int = Field(gt=0)
    season_id: int
    team_name: str = Field(min_length=1)
    abbrev: str
    wins: int = Field(ge=0)
    losses: int = Field(ge=0)
    ot_losses: int | None = Field(ge=0)
    win_pct: float = Field(ge=0, le=1)
    goals_for: int = Field(ge=0)
    goals_against: int = Field(ge=0)
    goal_difference: int

    @model_validator(mode='after')
    def check(self):
        if self.goals_for - self.goals_against != self.goal_difference or self.season_id % 10000 != self.season_id // 10000 + 1:
            raise ValueError('team consistency')
        return self


class Player(BaseModel):
    player_id: int = Field(gt=0)
    team_id: int = Field(gt=0)
    season_id: int
    position: str
    games_played: int = Field(ge=0, le=100)
    goals: int = Field(ge=0)
    assists: int = Field(ge=0)
    points: int = Field(ge=0)

    @model_validator(mode='after')
    def check(self):
        if self.points != self.goals + self.assists:
            raise ValueError('points mismatch')
        return self
