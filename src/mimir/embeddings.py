import asyncio

from nomic import embed as nomic_embed


async def embed(text: str, task_type: str = "search_query") -> list[float]:
    result = await asyncio.to_thread(
        nomic_embed.text,
        texts=[text],
        model="nomic-embed-text-v1.5",
        task_type=task_type,
        inference_mode="local",
    )
    return result["embeddings"][0]
