"""Worker async terbatas tanpa membuat satu task untuk setiap input."""

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from typing import TypeVar, cast

T = TypeVar("T")
R = TypeVar("R")


async def run_pool(
    items: Sequence[T],
    operation: Callable[[T], Awaitable[R]],
    *,
    workers: int,
    on_start: Callable[[int, T], Awaitable[None]] | None = None,
    on_result: Callable[[int, R], Awaitable[None]] | None = None,
) -> list[R]:
    """Urutan hasil mengikuti input; callback dipanggil saat kejadian terjadi.

    Kegagalan operasi/callback membatalkan seluruh worker dan diteruskan ke
    pemanggil. Semua task ditunggu sampai bersih, termasuk saat dibatalkan.
    """
    if type(workers) is not int or workers < 1:
        raise ValueError("Jumlah worker harus berupa bilangan bulat positif.")
    pending = iter(enumerate(items))
    results: list[R | None] = [None] * len(items)

    async def worker() -> None:
        # Pengambilan item tidak mengandung await, sehingga tidak berebut indeks.
        for index, item in pending:
            if on_start is not None:
                await on_start(index, item)
            result = await operation(item)
            results[index] = result
            if on_result is not None:
                await on_result(index, result)

    tasks = [asyncio.create_task(worker()) for _ in range(min(workers, len(items)))]
    try:
        await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    return cast(list[R], results)
