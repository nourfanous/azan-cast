"""Stand-in for the speaker library, so the tests need no installs and never reach a real speaker."""


def get_chromecast_from_cast_info(*args, **kwargs):
    raise AssertionError("A test tried to connect to a speaker")
