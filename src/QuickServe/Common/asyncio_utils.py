import asyncio
import time


async def async_run_command(
        cwd,
        command: list[str],
        text: bool = True,
        silence_timeout: float = 5 * 60,
        force_timeout: float = 10 * 60
):
    process = await asyncio.create_subprocess_exec(
        *command,
        cwd=cwd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE
    )

    start_time = last_output = time.monotonic()

    stdout = bytearray()
    stderr = bytearray()

    async def read_stream(stream, buffer):
        nonlocal last_output

        while chunk := await stream.read(4096):
            last_output = time.monotonic()
            buffer.extend(chunk)

    async def monitor():
        while process.returncode is None:
            now = time.monotonic()

            if now - start_time >= force_timeout:
                raise TimeoutError("Force timeout exceeded")

            if now - last_output >= silence_timeout:
                raise TimeoutError("Silence timeout exceeded")

            await asyncio.sleep(0.1)

    assert process.stdout
    assert process.stderr

    tasks = [
        asyncio.create_task(read_stream(process.stdout, stdout)),
        asyncio.create_task(read_stream(process.stderr, stderr)),
        asyncio.create_task(monitor())
    ]

    try:
        await asyncio.gather(*tasks)
        await process.wait()

    finally:
        if process.returncode is None:
            process.kill()

        await process.wait()

        for task in tasks:
            task.cancel()

        await asyncio.gather(*tasks, return_exceptions=True)

    if text:
        return stdout.decode(), stderr.decode(), process.returncode

    return bytes(stdout), bytes(stderr), process.returncode