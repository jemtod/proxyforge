import asyncio

import pytest

from proxyforge.core.concurrency import run_pool


@pytest.mark.parametrize("workers", [0, -1, True, 1.5])
def test_invalid_workers(workers):
    async def op(value):
        return value
    with pytest.raises(ValueError):
        asyncio.run(run_pool([], op, workers=workers))


def test_empty_input_has_no_operations_or_callbacks():
    async def unexpected(*args):
        raise AssertionError("Tidak boleh dipanggil")
    assert asyncio.run(run_pool([], unexpected, workers=5,
                                on_start=unexpected, on_result=unexpected)) == []


def test_out_of_order_results_keep_input_order():
    async def run():
        release = asyncio.Event()
        completed = []
        async def op(value):
            if value == 0:
                await release.wait()
            return value * 2
        async def on_result(index, value):
            completed.append(index)
            if index == 2:
                release.set()
        results = await asyncio.wait_for(run_pool([0, 1, 2], op, workers=2,
                                                  on_result=on_result), timeout=2)
        assert results == [0, 2, 4]
        assert completed == [1, 2, 0]
    asyncio.run(run())


@pytest.mark.parametrize("failure_at", ["operation", "on_start", "on_result", "cancel"])
def test_failure_or_cancellation_drains_all_tasks(failure_at):
    async def run():
        running = set()
        entered = asyncio.Event()
        async def op(value):
            running.add(value)
            try:
                if value == 0:
                    entered.set()
                    await asyncio.Event().wait()
                await entered.wait()
                if failure_at == "operation":
                    raise RuntimeError("operation")
                return value
            finally:
                running.remove(value)
        async def on_start(index, value):
            if index == 1 and failure_at == "on_start":
                raise RuntimeError("on_start")
        async def on_result(index, value):
            if failure_at == "on_result":
                raise RuntimeError("on_result")
        task = asyncio.create_task(run_pool([0, 1, 2], op, workers=2,
                                            on_start=on_start, on_result=on_result))
        if failure_at == "cancel":
            await entered.wait()
            task.cancel()
        expected = asyncio.CancelledError if failure_at == "cancel" else RuntimeError
        with pytest.raises(expected):
            await asyncio.wait_for(task, timeout=2)
        assert not running
        assert not [t for t in asyncio.all_tasks()
                    if t is not asyncio.current_task() and not t.done()]
    asyncio.run(run())
