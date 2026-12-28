import signal
from unittest.mock import Mock

import pytest
from helpers import OFFICE, OFFICE_UK, assert_logged

import history
import log
import run
import watch


@pytest.fixture
def watch_home(monkeypatch, config_for_dirs):
	"""Each callback simulates a change between polls. Stop after the last poll."""
	monkeypatch.setattr(run.io, 'read_config', lambda _: config_for_dirs)
	monkeypatch.setattr(
		run.moviedb,
		'search_series_page',
		Mock(
			return_value={
				'results': [OFFICE],
				'page': 1,
				'total_pages': 1,
			}
		),
	)
	monkeypatch.setattr(run.moviedb, 'get_episode', Mock(return_value='Pilot'))

	def start(*steps, dryrun=False, **options):
		changes = iter(steps)

		def poll(seconds):
			assert seconds > 0
			try:
				change = next(changes)
			except StopIteration:
				raise KeyboardInterrupt from None
			if change:
				change()

		monkeypatch.setattr(watch, 'sleep', poll)
		return run.main(dryrun=dryrun, watch=True, **options)

	return start


def test_watch_cli_modes():
	args = run.parser.parse_args(['--watch', '--quiet', '--recursive', '--auto', 'skip'])
	assert args.watch and args.quiet and args.recursive and args.auto == 'skip'
	assert not run.parser.parse_args([]).watch
	for mode in ('--history', '--undo'):
		with pytest.raises(SystemExit):
			run.parser.parse_args(['--watch', mode])


def test_quiet_watch_waits_per_file_and_journals_each_batch(
	watch_home, media_dirs, config_for_dirs, monkeypatch, capsys
):
	home, moved = media_dirs
	config_for_dirs['RECURSIVE_SCAN'] = True
	monkeypatch.setattr(log, '_quiet', True)
	existing = home / 'The Office S01E03.mp4'
	existing.write_text('already here')
	inbox = home / 'incoming'
	first = inbox / 'The Office S01E01.mp4'
	second = inbox / 'The Office S01E02.mp4'
	subtitle = first.with_suffix('.srt')

	def arrive():
		inbox.mkdir()
		first.write_text('video')
		subtitle.write_text('subtitles')
		second.write_text('part')

	def grow():
		assert first.exists() and second.exists()
		second.write_text('complete')

	def check_first_batch():
		assert not first.exists() and not subtitle.exists()
		assert second.read_text() == 'complete'
		assert len(history.load_history()['batches']) == 1

	assert watch_home(None, arrive, grow, check_first_batch, None) == 0
	assert existing.exists()
	assert not second.exists()
	season = moved / 'The Office (2005)' / 'Season 1'
	assert (season / 'S01E02 - Pilot.mp4').read_text() == 'complete'
	batches = history.load_history()['batches']
	assert [[m['src'] for m in b['moves']] for b in batches] == [
		[str(first), str(subtitle)],
		[str(second)],
	]
	out = capsys.readouterr().out
	assert len(out.splitlines()) == 2
	assert_logged(
		out, ('Done', '2 moved, 0 skipped, 0 failed'), ('Done', '1 moved, 0 skipped, 0 failed')
	)
	run.undo_batches(1, dryrun=False)
	assert second.exists() and not first.exists()


def test_preview_skips_empty_files_and_only_repeats_after_rearrival(watch_home, media_dirs, capsys):
	home, _ = media_dirs
	video = home / 'The Office S01E01.mp4'

	def arrive():
		video.write_text('video')

	assert (
		watch_home(
			video.touch,
			None,
			arrive,
			None,
			None,
			video.unlink,
			arrive,
			None,
			dryrun=True,
			auto='first',
		)
		== 0
	)
	assert capsys.readouterr().out.count('Done:') == 2
	assert video.exists()
	assert not history.load_history()['batches']


def test_quiet_watch_does_not_prompt_or_retry_unchanged_files(
	watch_home, media_dirs, monkeypatch, capsys
):
	home, _ = media_dirs
	monkeypatch.setattr(log, '_quiet', True)
	search = Mock(return_value={'results': [OFFICE, OFFICE_UK], 'page': 1, 'total_pages': 1})
	monkeypatch.setattr(run.moviedb, 'search_series_page', search)

	def arrive():
		(home / 'The Office S01E01.mp4').write_text('video')
		(home / 'bad name.mp4').write_text('invalid name')

	assert watch_home(arrive, None, None, None) == 1
	search.assert_called_once()
	out = capsys.readouterr().out
	assert out.count('bad name.mp4') == 1
	assert_logged(out, ('Done', '0 moved, 1 skipped, 0 failed'))
	assert not history.load_history()['batches']


def test_resume_writing_during_lookup_defers_move(watch_home, media_dirs, monkeypatch):
	home, moved = media_dirs
	video = home / 'The Office S01E01.mp4'

	def lookup(*args):
		if video.stat().st_size == 1:
			video.write_text('finished')
		return 'Pilot'

	monkeypatch.setattr(run.moviedb, 'get_episode', lookup)
	assert watch_home(lambda: video.write_text('a'), None, None, None) == 0
	assert next(moved.rglob('*.mp4')).read_text() == 'finished'
	assert len(history.load_history()['batches']) == 1


def test_interrupt_during_lookup_preserves_earlier_moves(watch_home, media_dirs, monkeypatch):
	home, _ = media_dirs
	first = home / 'The Office S01E01.mp4'
	second = home / 'The Office S01E02.mp4'

	def arrive():
		first.write_text('one')
		second.write_text('two')

	monkeypatch.setattr(run.moviedb, 'get_episode', Mock(side_effect=['Pilot', KeyboardInterrupt]))
	assert watch_home(arrive, None) == 0
	assert second.exists()
	assert history.load_history()['batches'][0]['moves'][0]['src'] == str(first)


@pytest.mark.parametrize('watching', [True, False])
def test_missing_home_reports_error(watch_home, media_dirs, capsys, watching):
	home, _ = media_dirs
	home.rmdir()
	assert run.main(dryrun=False, auto='first', recursive=True, watch=watching) == 1
	assert 'Error:' in capsys.readouterr().out


def test_ctrl_c_while_moving_finishes_and_records_companions(watch_home, media_dirs, monkeypatch):
	home, _ = media_dirs
	video = home / 'The Office S01E01.mp4'
	subtitle = video.with_suffix('.srt')
	move = run.io.move_file
	previous = signal.getsignal(signal.SIGINT)

	def arrive():
		video.write_text('video')
		subtitle.write_text('subtitles')

	def interrupt_move(src, dest):
		move(src, dest)
		if src == str(video):
			signal.raise_signal(signal.SIGINT)

	monkeypatch.setattr(run.io, 'move_file', interrupt_move)
	assert watch_home(arrive, None, lambda: pytest.fail('watch did not stop')) == 0
	assert signal.getsignal(signal.SIGINT) == previous
	assert len(history.load_history()['batches'][0]['moves']) == 2
	run.undo_batches(1, dryrun=False)
	assert video.exists() and subtitle.exists()


def test_file_disappears_between_listing_and_stat(watch_home, media_dirs, monkeypatch):
	home, _ = media_dirs
	video = home / 'The Office S01E01.mp4'
	signature = watch.signature

	def disappear(path):
		video.unlink()
		return signature(path)

	monkeypatch.setattr(watch, 'signature', disappear)
	assert watch_home(lambda: video.write_text('video'), None) == 0
	assert not history.load_history()['batches']


def test_watch_groups_simultaneous_arrivals_and_keeps_running_after_failure(
	watch_home, media_dirs, monkeypatch, capsys
):
	home, _ = media_dirs
	files = [home / f'The Office S01E0{n}.mp4' for n in range(1, 5)]

	def first_group():
		for video in files[:3]:
			video.write_text('video')

	lookup = Mock(side_effect=[run.moviedb.MovieDBException('unavailable'), 'Two', 'Three', 'Four'])
	monkeypatch.setattr(run.moviedb, 'get_episode', lookup)
	assert (
		watch_home(first_group, None, lambda: files[3].write_text('four'), None, auto='first') == 1
	)
	assert lookup.call_count == 4
	assert files[0].exists()
	assert [len(b['moves']) for b in history.load_history()['batches']] == [2, 1]
	assert_logged(capsys.readouterr().out, ('Done', '2 moved, 0 skipped, 1 failed'))
