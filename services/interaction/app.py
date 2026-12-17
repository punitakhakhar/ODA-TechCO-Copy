"""TMFC023 Party Interaction Management (TMF683) + Communication (TMF681) + event Hub (TMF688-style).
Plays the CRM / customer-communication role: every 'Notify Customer' step lands here."""
from pydantic import BaseModel
from common.app import create_app

app, store = create_app("interaction", "Party Interaction & Event Hub", "TMFC023", ["TMF683", "TMF681", "TMF688"])


class EventIn(BaseModel):
    eventType: str
    source: str
    event: dict


@app.post("/hub/events", tags=["TMF688"], status_code=201)
def receive(e: EventIn):
    return store.insert("event", e.model_dump(), "EVT")


@app.get("/events", tags=["TMF688"])
def events(limit: int = 200, eventType: str | None = None, source: str | None = None):
    return list(reversed(store.list("event", eventType=eventType, source=source)))[:limit]


class NoteIn(BaseModel):
    customerId: str
    subject: str
    message: str
    channel: str = "app"
    refType: str | None = None
    refId: str | None = None


@app.post("/notification", tags=["TMF681"], status_code=201)
def create_note(n: NoteIn):
    rec = store.insert("partyInteraction", {**n.model_dump(), "direction": "outbound", "status": "delivered"}, "INT")
    return rec


@app.get("/notification", tags=["TMF681"])
def list_notes(customerId: str | None = None, limit: int = 100):
    return list(reversed(store.list("partyInteraction", customerId=customerId)))[:limit]
