from pydantic import BaseModel, Field


class PushTokenCreate(BaseModel):
    # what Notifications.getExpoPushTokenAsync() returns in the app
    token: str = Field(pattern=r"^Expo(nent)?PushToken\[[^\[\]\s]+\]$", max_length=200)
