import os
import signal
from collections.abc import Iterator
from contextlib import contextmanager
from time import sleep

import file_io as io
import log

POLL_SECONDS = 5


def signature(path: str) -> tuple[int, int, int]:
	"""Detect replacements and same-size writes as well as growth."""
	stat = os.stat(path)
	return stat.st_size, stat.st_mtime_ns, stat.st_ino


def _snapshot(directory: str, recursive: bool) -> dict[str, tuple[int, int, int]]:
	files = {}
	for path in io.video_paths(directory, recursive=recursive):
		try:
			stamp = signature(os.path.join(directory, path))
		except FileNotFoundError:
			continue  # A temporary file disappeared between listing and stat.
		if stamp[0]:
			files[path] = stamp
	return files


def batches(directory: str, *, recursive: bool) -> Iterator[list[dict]]:
	"""Yield each new or changed video once, after a full poll without writes."""
	previous = _snapshot(directory, recursive)
	pending: set[str] = set()
	log.info(f'{directory} (Ctrl+C to stop)', prefix='Watching')
	while True:
		sleep(POLL_SECONDS)
		current = _snapshot(directory, recursive)
		changed = {path for path in current if previous.get(path) != current[path]}
		ready = [path for path in current if path in pending and path not in changed]
		previous, pending = current, changed

		found = io.parse_video_paths(ready)
		for video in found:
			video['watch_signature'] = current[video['rel_path']]
		if found:
			yield found


@contextmanager
def finish_moves() -> Iterator[None]:
	"""Delay Ctrl+C during a move (possibly a cross-device copy) or journal write."""
	interrupted = False

	def stop(signum, frame):
		nonlocal interrupted
		interrupted = True

	previous = signal.signal(signal.SIGINT, stop)
	try:
		yield
	finally:
		signal.signal(signal.SIGINT, previous)
	if interrupted:
		raise KeyboardInterrupt
