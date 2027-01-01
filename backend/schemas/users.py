from pydantic import BaseModel, Field


class PushTokenCreate(BaseModel):
    model_config = {"json_schema_extra": {"examples": [
        {"token": "ExponentPushToken[xxxxxxxxxxxxxxxxxxxxxx]"},
    ]}}

    # what Notifications.getExpoPushTokenAsync() returns in the app
    token: str = Field(pattern=r"^Expo(nent)?PushToken\[[^\[\]\s\x00]+\]$", max_length=200)
