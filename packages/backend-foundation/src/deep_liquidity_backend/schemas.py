from pydantic import BaseModel


class ServiceStatus(BaseModel):
    status: str

