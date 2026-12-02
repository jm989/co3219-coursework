import asyncio
from typing import Protocol

from .contracts import Story


class StaleVersion(Exception):
    pass


class StoryNotFound(Exception):
    pass


class StoryBackend(Protocol):
    async def get(self, story_id: str) -> Story: ...

    async def commit(self, story_id: str, base_version: int, passage: str, round_id: str) -> Story: ...


class DemoBackend:
    """Process-local demo state. Production requires the shared backend adapter."""

    def __init__(self):
        self.story = Story(
            id="demo", version=1,
            content="At midnight, Mina and Ravi found a strange device beside a sealed door.",
            facts=["The sealed door requires a key.", "It is midnight."],
        )
        self.lock = asyncio.Lock()

    async def get(self, story_id: str) -> Story:
        if story_id != self.story.id:
            raise StoryNotFound(story_id)
        return self.story.model_copy(deep=True)

    async def commit(self, story_id: str, base_version: int, passage: str, round_id: str) -> Story:
        async with self.lock:
            story = await self.get(story_id)
            if story.version != base_version:
                raise StaleVersion()
            self.story = story.model_copy(update={
                "version": base_version + 1, "content": f"{story.content}\n\n{passage}",
            })
            return self.story.model_copy(deep=True)
