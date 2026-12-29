import json
import os

import pytest
from helpers import PARSEABLE_FILENAMES, assert_logged

import file_io as io
import log


class TestReadConfig:
	def test_reads_json_config(self, config_file, sample_config):
		assert io.read_config(str(config_file)) == sample_config

	def test_missing_file_raises(self, tmp_path):
		with pytest.raises(FileNotFoundError):
			io.read_config(str(tmp_path / 'missing.json'))

	def test_invalid_json_raises(self, tmp_path):
		path = tmp_path / 'bad.json'
		path.write_text('{not json')
		with pytest.raises(json.JSONDecodeError):
			io.read_config(str(path))

	def test_missing_key_raises(self, tmp_path):
		path = tmp_path / 'config.json'
		path.write_text(json.dumps({'HOME': '/a', 'MOVED': '/b'}))
		with pytest.raises(io.FileIOException, match='MOVIEDB_KEY'):
			io.read_config(str(path))

	def test_empty_key_raises(self, tmp_path):
		path = tmp_path / 'config.json'
		path.write_text(
			json.dumps(
				{
					'MOVIEDB_KEY': '',
					'HOME': '/a',
					'MOVED': '/b',
				}
			)
		)
		with pytest.raises(io.FileIOException, match='MOVIEDB_KEY'):
			io.read_config(str(path))

	def test_equal_home_and_moved_raises(self, tmp_path):
		path = tmp_path / 'config.json'
		shared = tmp_path / 'library'
		shared.mkdir()
		path.write_text(
			json.dumps(
				{
					'MOVIEDB_KEY': 'key',
					'HOME': str(shared),
					'MOVED': str(shared),
				}
			)
		)
		with pytest.raises(io.FileIOException, match='different directories'):
			io.read_config(str(path))

	def test_equal_home_and_moved_after_normalization_raises(self, tmp_path):
		path = tmp_path / 'config.json'
		shared = tmp_path / 'library'
		shared.mkdir()
		path.write_text(
			json.dumps(
				{
					'MOVIEDB_KEY': 'key',
					'HOME': str(shared) + '/.',
					'MOVED': str(shared),
				}
			)
		)
		with pytest.raises(io.FileIOException, match='different directories'):
			io.read_config(str(path))

	def test_nested_home_inside_moved_raises(self, tmp_path):
		path = tmp_path / 'config.json'
		moved = tmp_path / 'moved'
		home = moved / 'inbox'
		home.mkdir(parents=True)
		path.write_text(
			json.dumps(
				{
					'MOVIEDB_KEY': 'key',
					'HOME': str(home),
					'MOVED': str(moved),
				}
			)
		)
		with pytest.raises(io.FileIOException, match='must not nest'):
			io.read_config(str(path))

	def test_nested_moved_inside_home_raises(self, tmp_path):
		path = tmp_path / 'config.json'
		home = tmp_path / 'home'
		moved = home / 'archive'
		moved.mkdir(parents=True)
		path.write_text(
			json.dumps(
				{
					'MOVIEDB_KEY': 'key',
					'HOME': str(home),
					'MOVED': str(moved),
				}
			)
		)
		with pytest.raises(io.FileIOException, match='must not nest'):
			io.read_config(str(path))

	@pytest.mark.parametrize('root_key', ['HOME', 'MOVED'])
	def test_filesystem_root_raises(self, tmp_path, root_key):
		path = tmp_path / 'config.json'
		config = {
			'MOVIEDB_KEY': 'key',
			'HOME': str(tmp_path / 'home'),
			'MOVED': str(tmp_path / 'moved'),
		}
		config[root_key] = tmp_path.anchor
		path.write_text(json.dumps(config))
		with pytest.raises(io.FileIOException, match='must not nest'):
			io.read_config(str(path))

	def test_sibling_with_shared_prefix_is_accepted(self, tmp_path):
		path = tmp_path / 'config.json'
		config = {
			'MOVIEDB_KEY': 'key',
			'HOME': str(tmp_path / 'tv'),
			'MOVED': str(tmp_path / 'tv-sorted'),
		}
		path.write_text(json.dumps(config))
		assert io.read_config(str(path)) == config

	def test_example_config_is_valid(self):
		example = os.path.join(os.path.dirname(io.__file__), 'config-example.json')
		assert io.read_config(example)['PLATFORM'] == 'plex'


class TestIsVideoFile:
	@pytest.mark.parametrize(
		'filename',
		[
			'show.mp4',
			'show.mkv',
			'show.avi',
			'show.flv',
			'show.m4v',
			'show.MP4',
			'show.MkV',
		],
	)
	def test_video_extensions(self, filename):
		assert io.is_video_file(filename) is True

	@pytest.mark.parametrize(
		'filename',
		[
			'show.txt',
			'show.nfo',
			'show.srt',
			'show',
		],
	)
	def test_non_video_extensions(self, filename):
		assert io.is_video_file(filename) is False


class TestIsSubtitleFile:
	@pytest.mark.parametrize(
		'filename',
		[
			'show.srt',
			'show.ass',
			'show.ssa',
			'show.vtt',
			'show.sub',
			'show.SRT',
		],
	)
	def test_subtitle_extensions(self, filename):
		assert io.is_subtitle_file(filename) is True

	@pytest.mark.parametrize(
		'filename',
		[
			'show.mp4',
			'show.txt',
			'show',
		],
	)
	def test_non_subtitle_extensions(self, filename):
		assert io.is_subtitle_file(filename) is False


class TestFindSubtitleCompanions:
	def test_matches_plain_and_lang_tagged_subs(self, tmp_path):
		video = 'The Office S01E01.mp4'
		(tmp_path / video).write_text('video')
		(tmp_path / 'The Office S01E01.srt').write_text('sub')
		(tmp_path / 'The Office S01E01.en.srt').write_text('en')
		(tmp_path / 'The Office S01E01.ass').write_text('ass')
		(tmp_path / 'The Office S01E02.srt').write_text('other')
		(tmp_path / 'readme.txt').write_text('notes')

		found = io.find_subtitle_companions(str(tmp_path), video)

		assert found == [
			{'filename': 'The Office S01E01.ass', 'extension': 'ass', 'lang': None},
			{'filename': 'The Office S01E01.en.srt', 'extension': 'srt', 'lang': 'en'},
			{'filename': 'The Office S01E01.srt', 'extension': 'srt', 'lang': None},
		]

	def test_returns_empty_when_no_companions(self, tmp_path):
		video = 'The Office S01E01.mp4'
		(tmp_path / video).write_text('video')
		assert io.find_subtitle_companions(str(tmp_path), video) == []

	def test_ignores_directories_and_non_subtitle_siblings(self, tmp_path):
		video = 'The Office S01E01.mp4'
		(tmp_path / video).write_text('video')
		(tmp_path / 'The Office S01E01.extras').mkdir()
		(tmp_path / 'The Office S01E01.txt').write_text('notes')
		(tmp_path / 'The Office S01E01..srt').write_text('empty-lang')
		(tmp_path / 'The Office S01E01.srt').write_text('sub')

		found = io.find_subtitle_companions(str(tmp_path), video)

		assert found == [{'filename': 'The Office S01E01.srt', 'extension': 'srt', 'lang': None}]


class TestFindSidecarFiles:
	def test_matches_nfo_and_artwork(self, tmp_path):
		video = 'The Office S01E01.mkv'
		(tmp_path / video).write_text('video')
		(tmp_path / 'The Office S01E01.nfo').write_text('nfo')
		(tmp_path / 'The Office S01E01.JPG').write_text('jpg')
		(tmp_path / 'The Office S01E01.png').write_text('png')
		(tmp_path / 'The Office S01E01.srt').write_text('sub')
		(tmp_path / 'The Office S01E01-poster.jpg').write_text('other')
		(tmp_path / 'The Office S01E02.nfo').write_text('other')

		assert io.find_sidecar_files(str(tmp_path), video) == [
			{'filename': 'The Office S01E01.JPG', 'extension': 'jpg'},
			{'filename': 'The Office S01E01.nfo', 'extension': 'nfo'},
			{'filename': 'The Office S01E01.png', 'extension': 'png'},
		]

	def test_ignores_directories(self, tmp_path):
		video = 'The Office S01E01.mkv'
		(tmp_path / video).write_text('video')
		(tmp_path / 'The Office S01E01.jpg').mkdir()
		assert io.find_sidecar_files(str(tmp_path), video) == []

	def test_sidecar_filename(self):
		assert io.get_sidecar_filename('a.nfo', 1, 2, 'Pilot', 'nfo') == 'S01E02 - Pilot.nfo'


class TestParseFilename:
	@pytest.mark.parametrize(
		'key, expected',
		[
			(
				's01e01',
				{
					'name': 'The Office',
					'season': 1,
					'episode': 1,
					'year': None,
					'extension': 'mp4',
				},
			),
			(
				'1x01',
				{
					'name': 'The Office',
					'season': 1,
					'episode': 1,
					'year': None,
					'extension': 'mkv',
				},
			),
			(
				'compact',
				{
					'name': 'The Office',
					'season': 1,
					'episode': 2,
					'year': None,
					'extension': 'avi',
				},
			),
			(
				'with_year',
				{
					'name': 'The Office',
					'season': 2,
					'episode': 3,
					'year': 2005,
					'extension': 'm4v',
				},
			),
			(
				'encoder_prefix',
				{
					'name': 'Yomi no Tsugai',
					'season': 1,
					'episode': 16,
					'year': None,
					'extension': 'mkv',
				},
			),
			(
				'encoder_with_title',
				{
					'name': 'Daemons Of The Shadow Realm',
					'season': 1,
					'episode': 6,
					'year': None,
					'extension': 'mkv',
				},
			),
		],
	)
	def test_parse_formats(self, key, expected):
		filename = PARSEABLE_FILENAMES[key]
		result = io.parse_filename(filename)
		assert result['name'] == expected['name']
		assert result['season'] == expected['season']
		assert result['episode'] == expected['episode']
		assert result['extension'] == expected['extension']
		assert result.get('year') == expected.get('year')
		assert result['filename'] == filename

	def test_dots_in_name_become_spaces(self):
		result = io.parse_filename('The.Office.S01E01.mp4')
		assert result['name'] == 'The Office'
		assert result['year'] is None

	@pytest.mark.parametrize(
		'filename, name, year, season, episode',
		[
			('The.Office.2005.S01E01.mp4', 'The Office', 2005, 1, 1),
			('The Office (2005) S01E01.mp4', 'The Office', 2005, 1, 1),
			('The.Office.(2005).S01E01.mkv', 'The Office', 2005, 1, 1),
			('The Office 2005 1x02.mkv', 'The Office', 2005, 1, 2),
			('[Group] Show Name 2020 S01E01.mkv', 'Show Name', 2020, 1, 1),
		],
	)
	def test_extracts_year_from_filename(self, filename, name, year, season, episode):
		result = io.parse_filename(filename)
		assert result['name'] == name
		assert result['year'] == year
		assert result['season'] == season
		assert result['episode'] == episode

	def test_unmatched_filename_raises(self):
		with pytest.raises(io.FileIOException, match='Filename not matched'):
			io.parse_filename('not_a_valid_filename.mp4')


class TestWinsafeFilename:
	def test_strips_unsafe_characters(self):
		unsafe = 'S01E01 - Episode: "Title"?.mp4'
		assert io.winsafe_filename(unsafe) == 'S01E01 - Episode Title.mp4'


class TestGetFilename:
	def test_zero_pads_season_and_episode(self):
		result = io.get_filename('orig.mp4', 1, 2, 'Pilot', 'mp4')
		assert result == 'S01E02 - Pilot.mp4'

	def test_no_padding_for_double_digits(self):
		result = io.get_filename('orig.mp4', 10, 12, 'Finale', 'mkv')
		assert result == 'S10E12 - Finale.mkv'

	def test_strips_unsafe_chars_from_episode_name(self):
		result = io.get_filename('orig.mp4', 1, 1, 'Pilot: "Start"', 'mp4')
		assert result == 'S01E01 - Pilot Start.mp4'


class TestGetSubtitleFilename:
	def test_inserts_en_language_tag(self):
		result = io.get_subtitle_filename('orig.srt', 1, 1, 'Pilot', 'srt')
		assert result == 'S01E01 - Pilot.en.srt'

	def test_uses_explicit_language_tag(self):
		result = io.get_subtitle_filename('orig.fr.srt', 1, 1, 'Pilot', 'srt', lang='fr')
		assert result == 'S01E01 - Pilot.fr.srt'

	def test_preserves_subtitle_extension(self):
		result = io.get_subtitle_filename('orig.ass', 2, 3, 'Title', 'ass')
		assert result == 'S02E03 - Title.en.ass'

	def test_strips_unsafe_chars_from_episode_name(self):
		result = io.get_subtitle_filename('orig.srt', 1, 1, 'Pilot: "Start"', 'srt')
		assert result == 'S01E01 - Pilot Start.en.srt'


class TestFindFiles:
	def test_finds_parseable_video_files(self, tmp_path):
		for filename in PARSEABLE_FILENAMES.values():
			(tmp_path / filename).write_text('video')
		(tmp_path / 'readme.txt').write_text('notes')

		found = io.find_files(str(tmp_path))

		assert len(found) == len(PARSEABLE_FILENAMES)
		names = {f['filename'] for f in found}
		assert names == set(PARSEABLE_FILENAMES.values())

	def test_skips_unparseable_video_files(self, tmp_path, capsys):
		(tmp_path / 'bad name.mp4').write_text('video')
		(tmp_path / PARSEABLE_FILENAMES['s01e01']).write_text('video')

		found = io.find_files(str(tmp_path))

		assert len(found) == 1
		assert found[0]['filename'] == PARSEABLE_FILENAMES['s01e01']
		assert_logged(capsys.readouterr().out, ('Error', 'bad name.mp4'))

	def test_ignores_non_video_files(self, tmp_path):
		(tmp_path / 'notes.txt').write_text('notes')
		(tmp_path / PARSEABLE_FILENAMES['s01e01']).write_text('video')

		found = io.find_files(str(tmp_path))

		assert len(found) == 1

	def test_sets_rel_path_for_top_level_files(self, tmp_path):
		filename = PARSEABLE_FILENAMES['s01e01']
		(tmp_path / filename).write_text('video')

		found = io.find_files(str(tmp_path))

		assert found[0]['rel_path'] == filename

	def test_recursive_finds_nested_videos(self, tmp_path):
		nested = tmp_path / 'downloads'
		nested.mkdir()
		filename = PARSEABLE_FILENAMES['s01e01']
		(nested / filename).write_text('video')
		(tmp_path / 'readme.txt').write_text('notes')

		found = io.find_files(str(tmp_path), recursive=True)

		assert len(found) == 1
		assert found[0]['rel_path'] == os.path.join('downloads', filename)

	def test_non_recursive_skips_nested_videos(self, tmp_path):
		nested = tmp_path / 'downloads'
		nested.mkdir()
		(nested / PARSEABLE_FILENAMES['s01e01']).write_text('video')

		found = io.find_files(str(tmp_path), recursive=False)

		assert found == []

	def test_recursive_skips_non_file_entries(self, tmp_path):
		nested = tmp_path / 'downloads'
		nested.mkdir()
		filename = PARSEABLE_FILENAMES['s01e01']
		(nested / filename).write_text('video')
		try:
			(nested / 'ghost.mp4').symlink_to('/no/such/path')
		except OSError:
			pytest.skip('symlinks unavailable')

		found = io.find_files(str(tmp_path), recursive=True)

		assert len(found) == 1
		assert found[0]['rel_path'] == os.path.join('downloads', filename)


class TestPromptUser:
	def test_empty_input_selects_first(self, series_list, monkeypatch):
		monkeypatch.setattr('builtins.input', lambda _: '')
		chosen = io.prompt_user('The Office', series_list)
		assert chosen == series_list[0]

	def test_ignore_returns_none(self, series_list, monkeypatch):
		monkeypatch.setattr('builtins.input', lambda _: 'i')
		assert io.prompt_user('The Office', series_list) is None

	def test_valid_choice_selects_entry(self, series_list, monkeypatch):
		monkeypatch.setattr('builtins.input', lambda _: '2')
		chosen = io.prompt_user('The Office', series_list)
		assert chosen == series_list[1]

	def test_invalid_choice_raises(self, series_list, monkeypatch):
		monkeypatch.setattr('builtins.input', lambda _: '99')
		with pytest.raises(io.FileIOException, match='Invalid input'):
			io.prompt_user('The Office', series_list)

	def test_non_numeric_input_raises(self, series_list, monkeypatch):
		monkeypatch.setattr('builtins.input', lambda _: 'abc')
		with pytest.raises(io.FileIOException, match='Invalid input'):
			io.prompt_user('The Office', series_list)

	def test_prints_name_without_year(self, series_list_without_year, monkeypatch, capsys):
		monkeypatch.setattr('builtins.input', lambda _: '')
		io.prompt_user('Mystery Show', series_list_without_year)
		assert '(1) Mystery Show\n' in capsys.readouterr().out

	def test_prints_country_when_present(self, series_list, monkeypatch, capsys):
		monkeypatch.setattr('builtins.input', lambda _: '')
		io.prompt_user('The Office', series_list)
		out = capsys.readouterr().out
		assert '(1) The Office (2005) [US]\n' in out
		assert '(2) The Office (2001) [GB]\n' in out

	def test_omits_country_when_missing(self, monkeypatch, capsys):
		series = [{'id': 1, 'name': 'Survivor', 'year': 2000}]
		monkeypatch.setattr('builtins.input', lambda _: '')
		io.prompt_user('Survivor', series)
		assert '(1) Survivor (2000)\n' in capsys.readouterr().out

	def test_prints_multiple_countries(self, monkeypatch, capsys):
		series = [{'id': 1, 'name': 'International Show', 'year': 2020, 'country': ['US', 'CA']}]
		monkeypatch.setattr('builtins.input', lambda _: '')
		io.prompt_user('International Show', series)
		assert '(1) International Show (2020) [US, CA]\n' in capsys.readouterr().out

	def test_next_page_without_handler_raises(self, series_list, monkeypatch):
		monkeypatch.setattr('builtins.input', lambda _: 'n')
		with pytest.raises(io.FileIOException, match='Invalid input'):
			io.prompt_user('The Office', series_list)

	def test_next_page_refreshes_options(self, series_list, monkeypatch):
		inputs = iter(['n', '2'])
		monkeypatch.setattr('builtins.input', lambda _: next(inputs))
		chosen = io.prompt_user(
			'The Office',
			[series_list[0]],
			can_fetch_more=lambda: True,
			fetch_more=lambda: series_list,
		)
		assert chosen == series_list[1]

	def test_passes_styled_prompt_to_input(self, series_list, monkeypatch):
		seen = {}

		def fake_input(prompt):
			seen['prompt'] = prompt
			return ''

		monkeypatch.setattr('builtins.input', fake_input)
		monkeypatch.setattr('sys.stdout.isatty', lambda: True)
		io.prompt_user('The Office', series_list)
		assert seen['prompt'] == (
			f'{log.BOLD}{log.CYAN}Select correct series for The Office ("i" to ignore): {log.RESET}'
		)


class TestMoveFileExists:
	def test_raises_when_destination_already_exists(self, tmp_path):
		src = tmp_path / 'src.mp4'
		dest = tmp_path / 'dest.mp4'
		src.write_text('src')
		dest.write_text('dest')

		with pytest.raises(io.FileIOException, match='already Exists'):
			io.move_file(str(src), str(dest))


class TestRenameAndMove:
	@pytest.fixture
	def dirs(self, tmp_path):
		home = tmp_path / 'home'
		moved = tmp_path / 'moved'
		home.mkdir()
		moved.mkdir()
		return home, moved

	def test_moves_file_with_year(self, dirs, capsys):
		home, moved = dirs
		orig = 'The Office S01E01.mp4'
		new_name = 'S01E01 - Pilot.mp4'
		(home / orig).write_text('video')

		io.rename_and_move(str(home), orig, str(moved), new_name, 'The Office', 2005, 1)

		expected = moved / 'The Office (2005)' / 'Season 1' / new_name
		assert expected.exists()
		assert not (home / orig).exists()
		assert_logged(capsys.readouterr().out, ('Moved', str(expected)))

	def test_moves_file_without_year(self, dirs):
		home, moved = dirs
		orig = 'Show S01E01.mp4'
		new_name = 'S01E01 - Pilot.mp4'
		(home / orig).write_text('video')

		io.rename_and_move(str(home), orig, str(moved), new_name, 'Show', None, 1)

		expected = moved / 'Show' / 'Season 1' / new_name
		assert expected.exists()

	def test_moves_file_when_folders_already_exist(self, dirs, capsys):
		home, moved = dirs
		orig = 'Show S01E01.mp4'
		new_name = 'S01E01 - Pilot.mp4'
		(home / orig).write_text('video')
		season_dir = moved / 'Show (2005)' / 'Season 1'
		season_dir.mkdir(parents=True)

		io.rename_and_move(str(home), orig, str(moved), new_name, 'Show', 2005, 1)

		assert (season_dir / new_name).exists()
		assert not (home / orig).exists()
		assert_logged(
			capsys.readouterr().out,
			('Moved', str(season_dir / new_name)),
		)

	def test_skips_when_destination_exists_even_if_source_differs(self, dirs, capsys):
		home, moved = dirs
		orig = 'Show S01E01.mp4'
		new_name = 'S01E01 - Pilot.mp4'
		(home / orig).write_text('video')
		season_dir = moved / 'Show (2005)' / 'Season 1'
		season_dir.mkdir(parents=True)
		dest = season_dir / new_name
		dest.write_text('existing')

		path, moved_flag = io.rename_and_move(
			str(home), orig, str(moved), new_name, 'Show', 2005, 1
		)

		assert path == str(dest)
		assert moved_flag is False
		assert (home / orig).exists()
		assert dest.read_text() == 'existing'
		assert_logged(capsys.readouterr().out, ('Already', str(dest)))

	def test_skips_when_destination_exists_and_source_gone(self, dirs, capsys):
		home, moved = dirs
		orig = 'Show S01E01.mp4'
		new_name = 'S01E01 - Pilot.mp4'
		season_dir = moved / 'Show (2005)' / 'Season 1'
		season_dir.mkdir(parents=True)
		dest = season_dir / new_name
		dest.write_text('video')

		path, moved_flag = io.rename_and_move(
			str(home), orig, str(moved), new_name, 'Show', 2005, 1
		)

		assert path == str(dest)
		assert moved_flag is False
		assert_logged(capsys.readouterr().out, ('Already', str(dest)))

	def test_skips_when_destination_exists_and_source_remains(self, dirs, capsys):
		home, moved = dirs
		orig = 'Show S01E01.mp4'
		new_name = 'S01E01 - Pilot.mp4'
		payload = 'same-bytes'
		(home / orig).write_text(payload)
		season_dir = moved / 'Show (2005)' / 'Season 1'
		season_dir.mkdir(parents=True)
		dest = season_dir / new_name
		dest.write_text(payload)

		path, moved_flag = io.rename_and_move(
			str(home), orig, str(moved), new_name, 'Show', 2005, 1
		)

		assert path == str(dest)
		assert moved_flag is False
		assert (home / orig).exists()
		assert_logged(capsys.readouterr().out, ('Already', str(dest)))

	def test_sanitizes_unsafe_show_name(self, dirs):
		home, moved = dirs
		orig = 'Show S01E01.mp4'
		new_name = 'S01E01 - Pilot.mp4'
		(home / orig).write_text('video')

		io.rename_and_move(str(home), orig, str(moved), new_name, 'Evil/Name:Show', 2005, 1)

		expected = moved / 'EvilNameShow (2005)' / 'Season 1' / new_name
		assert expected.exists()
		assert not (moved / 'Evil').exists()
		assert not (home / orig).exists()

	def test_empty_sanitized_show_name_raises(self, dirs):
		home, moved = dirs
		orig = 'Show S01E01.mp4'
		new_name = 'S01E01 - Pilot.mp4'
		(home / orig).write_text('video')

		with pytest.raises(io.FileIOException, match='empty after sanitization'):
			io.rename_and_move(str(home), orig, str(moved), new_name, '://', 2005, 1)

	def test_cross_device_move_falls_back_to_copy(self, dirs, monkeypatch):
		home, moved = dirs
		orig = 'Show S01E01.mp4'
		new_name = 'S01E01 - Pilot.mp4'
		(home / orig).write_text('video')

		def fail_replace(src, dst):
			raise OSError('Invalid cross-device link')

		monkeypatch.setattr(io.os, 'replace', fail_replace)

		io.rename_and_move(str(home), orig, str(moved), new_name, 'Show', 2005, 1)

		expected = moved / 'Show (2005)' / 'Season 1' / new_name
		assert expected.exists()
		assert expected.read_text() == 'video'
		assert not (home / orig).exists()

	def test_cross_device_copy_failure_cleans_reserved_dest(self, dirs, monkeypatch):
		home, moved = dirs
		orig = 'Show S01E01.mp4'
		new_name = 'S01E01 - Pilot.mp4'
		(home / orig).write_text('video')

		def fail_replace(src, dst):
			raise OSError('Invalid cross-device link')

		def fail_copy(src, dst):
			raise OSError('disk full')

		monkeypatch.setattr(io.os, 'replace', fail_replace)
		monkeypatch.setattr(io.shutil, 'copy2', fail_copy)

		with pytest.raises(io.FileIOException, match='Failed to move'):
			io.rename_and_move(str(home), orig, str(moved), new_name, 'Show', 2005, 1)

		expected = moved / 'Show (2005)' / 'Season 1' / new_name
		assert not expected.exists()
		assert (home / orig).exists()

	def test_cross_device_cleanup_ignores_unlink_errors(self, dirs, monkeypatch):
		home, moved = dirs
		orig = 'Show S01E01.mp4'
		new_name = 'S01E01 - Pilot.mp4'
		(home / orig).write_text('video')

		def fail_replace(src, dst):
			raise OSError('Invalid cross-device link')

		def fail_copy(src, dst):
			raise OSError('disk full')

		def fail_unlink(path):
			raise OSError('busy')

		monkeypatch.setattr(io.os, 'replace', fail_replace)
		monkeypatch.setattr(io.shutil, 'copy2', fail_copy)
		monkeypatch.setattr(io.os, 'unlink', fail_unlink)

		with pytest.raises(io.FileIOException, match='Failed to move'):
			io.rename_and_move(str(home), orig, str(moved), new_name, 'Show', 2005, 1)

		assert (home / orig).exists()


class TestRemoveEmptyParents:
	def test_removes_empty_parents_but_stops_at_boundary(self, tmp_path):
		moved = tmp_path / 'moved'
		show = moved / 'The Office (2005)'
		season = show / 'Season 1'
		file_path = season / 'S01E01 - Pilot.mp4'
		season.mkdir(parents=True)

		io.remove_empty_parents(str(file_path), stop_at=str(moved))

		assert not season.exists()
		assert not show.exists()
		assert moved.exists()

	def test_stop_at_survives_even_when_empty(self, tmp_path):
		moved = tmp_path / 'moved'
		moved.mkdir()
		file_path = moved / 'orphan.mp4'

		io.remove_empty_parents(str(file_path), stop_at=str(moved))

		assert moved.exists()
		assert tmp_path.exists()

	def test_stop_at_with_relative_path(self, tmp_path, monkeypatch):
		monkeypatch.chdir(tmp_path)
		moved = tmp_path / 'moved'
		show = moved / 'Show'
		season = show / 'Season 1'
		file_path = season / 'S01E01 - Pilot.mp4'
		season.mkdir(parents=True)

		io.remove_empty_parents(str(file_path), stop_at='moved')

		assert not season.exists()
		assert not show.exists()
		assert moved.exists()

	def test_does_not_remove_non_empty_parent(self, tmp_path):
		moved = tmp_path / 'moved'
		show = moved / 'Show'
		season = show / 'Season 1'
		file_path = season / 'S01E01 - Pilot.mp4'
		season.mkdir(parents=True)
		(season / 'other.mp4').write_text('keep')

		io.remove_empty_parents(str(file_path), stop_at=str(moved))

		assert season.exists()
		assert show.exists()
		assert moved.exists()
		assert (season / 'other.mp4').exists()

	def test_without_stop_at_removes_all_empty_parents(self, tmp_path):
		(tmp_path / 'keep').write_text('anchor')
		root = tmp_path / 'root'
		nested = root / 'a' / 'b' / 'c'
		file_path = nested / 'file.mp4'
		nested.mkdir(parents=True)

		io.remove_empty_parents(str(file_path))

		assert not (root / 'a').exists()
		assert not root.exists()
		assert tmp_path.exists()
		assert (tmp_path / 'keep').exists()


class TestAbsolute:
	def test_bare_number_records_absolute(self):
		result = io.parse_filename('Show - 105.mkv')
		assert (result['season'], result['episode'], result['absolute']) == (1, 5, 105)

	def test_prompt_numbering(self, monkeypatch):
		choices = [(1, 5, 'A'), (3, 2, 'B')]
		for answer, expected in [('', (1, 5)), ('2', (3, 2)), ('i', None)]:
			monkeypatch.setattr('builtins.input', lambda _, a=answer: a)
			assert io.prompt_numbering('x', choices) == expected
		for bad in ('zz', '9'):
			monkeypatch.setattr('builtins.input', lambda _, b=bad: b)
			with pytest.raises(io.FileIOException):
				io.prompt_numbering('x', choices)


class TestPlatforms:
	def test_resolve_default_and_case(self):
		assert io.resolve_platform(None) is io.Platform.plex
		assert io.resolve_platform(' Jellyfin ') is io.Platform.jellyfin
		assert io.resolve_platform(io.Platform.emby) is io.Platform.emby

	def test_resolve_unknown(self):
		with pytest.raises(io.FileIOException, match='Unknown platform'):
			io.resolve_platform('netflix')

	def test_read_config_rejects_unknown_platform(self, tmp_path, sample_config):
		path = tmp_path / 'config.json'
		path.write_text(json.dumps({**sample_config, 'PLATFORM': 'nope'}))
		with pytest.raises(io.FileIOException, match='Unknown platform'):
			io.read_config(str(path))

	def test_read_config_normalizes_platform(self, tmp_path, sample_config):
		path = tmp_path / 'config.json'
		path.write_text(json.dumps({**sample_config, 'PLATFORM': 'KODI'}))
		assert io.read_config(str(path))['PLATFORM'] == 'kodi'

	@pytest.mark.parametrize(
		('platform', 'expected'),
		[
			(io.Platform.plex, 'S01E02 - Pilot.mkv'),
			(io.Platform.jellyfin, 'Show S01E02 - Pilot.mkv'),
			(io.Platform.emby, 'Show - S01E02 - Pilot.mkv'),
			(io.Platform.kodi, 'Show - S01E02 - Pilot.mkv'),
		],
	)
	def test_get_filename(self, platform, expected):
		result = io.get_filename('o.mkv', 1, 2, 'Pilot', 'mkv', show='Show', platform=platform)
		assert result == expected

	def test_subtitle_and_sidecar_follow_platform(self):
		sub = io.get_subtitle_filename(
			'o.srt', 1, 2, 'Pilot', 'srt', 'fr', show='Show', platform=io.Platform.emby
		)
		assert sub == 'Show - S01E02 - Pilot.fr.srt'
		side = io.get_sidecar_filename(
			'o.nfo', 1, 2, 'Pilot', 'nfo', show='Show', platform=io.Platform.kodi
		)
		assert side == 'Show - S01E02 - Pilot.nfo'

	@pytest.mark.parametrize(
		('platform', 'season_dir'),
		[
			(io.Platform.plex, 'Season 1'),
			(io.Platform.jellyfin, 'Season 01'),
			(io.Platform.emby, 'Season 01'),
			(io.Platform.kodi, 'Season 01'),
		],
	)
	def test_rename_and_move_folders(self, tmp_path, platform, season_dir):
		home, moved = tmp_path / 'home', tmp_path / 'moved'
		home.mkdir()
		moved.mkdir()
		(home / 'a.mkv').write_text('x')
		path, did_move = io.rename_and_move(
			str(home), 'a.mkv', str(moved), 'new.mkv', 'Show', 2005, 1, platform
		)
		assert did_move
		assert path == str(moved / 'Show (2005)' / season_dir / 'new.mkv')


class TestMultiEpisode:
	@pytest.mark.parametrize(
		'filename, end',
		[
			('The Office S01E01E02.mkv', 2),
			('The Office S01E01-E02.mkv', 2),
			('The.Office.S01E01-E02.mkv', 2),
			('The Office S01E01 - E02.mkv', 2),
			('The Office S01E01E02E03.mkv', 3),
			('The Office S01E01-E02-E03.mkv', 3),
			('The Office S01E01-E03.mkv', 3),
		],
	)
	def test_parses_range(self, filename, end):
		parsed = io.parse_filename(filename)
		assert parsed['name'] == 'The Office'
		assert (parsed['season'], parsed['episode'], parsed['episode_end']) == (1, 1, end)

	@pytest.mark.parametrize(
		'filename',
		[
			'The Office S01E06 - Title.mkv',
			'The Office S01E01.mkv',
			'Show S01E01E01.mkv',
			'Show S01E03E01.mkv',
			'Show S01E01E02E04.mkv',
		],
	)
	def test_single_episode_has_no_end(self, filename):
		assert io.parse_filename(filename)['episode_end'] is None

	@pytest.mark.parametrize(
		'platform, expected',
		[
			(io.Platform.plex, 'S01E01-E02 - A - B.mkv'),
			(io.Platform.jellyfin, 'Show S01E01-E02 - A - B.mkv'),
			(io.Platform.emby, 'Show - S01E01-E02 - A - B.mkv'),
			(io.Platform.kodi, 'Show - S01E01-E02 - A - B.mkv'),
		],
	)
	def test_filename_range(self, platform, expected):
		name = io.get_filename(
			'x.mkv', 1, 1, 'A - B', 'mkv', show='Show', platform=platform, episode_end=2
		)
		assert name == expected

	def test_subtitle_and_sidecar_range(self):
		assert (
			io.get_subtitle_filename('x.srt', 1, 1, 'A - B', 'srt', episode_end=2)
			== 'S01E01-E02 - A - B.en.srt'
		)
		assert (
			io.get_sidecar_filename('x.nfo', 1, 1, 'A - B', 'nfo', episode_end=2)
			== 'S01E01-E02 - A - B.nfo'
		)


class TestEpisodeLabelTemplates:
	def test_platform_can_override_range_style(self, monkeypatch):
		custom = {
			**io.PLATFORM_TEMPLATES[io.Platform.plex],
			'episode_range_label': 'E{episode:02d}E{episode_end:02d}',
		}
		monkeypatch.setitem(io.PLATFORM_TEMPLATES, io.Platform.plex, custom)
		assert io.get_filename('x.mkv', 1, 1, 'A - B', 'mkv', episode_end=2) == (
			'S01E01E02 - A - B.mkv'
		)
		assert io.get_filename('x.mkv', 1, 1, 'A', 'mkv') == 'S01E01 - A.mkv'
