import asyncio
import json

from jobhunter.platforms.boss import BossZhipinAdapter


class FakeTab:
    def __init__(self, code, has_user_data=True):
        self.code = code
        self.has_user_data = has_user_data

    async def evaluate(self, expression, **kwargs):
        return json.dumps(
            {
                "httpStatus": 200,
                "code": self.code,
                "hasUserData": self.has_user_data,
            }
        )


class LoginPageTab(FakeTab):
    def __init__(self):
        super().__init__(code=7, has_user_data=False)
        self.urls = []

    async def get(self, url):
        self.urls.append(url)

    async def sleep(self, seconds):
        return None


def test_boss_login_requires_valid_user_info():
    adapter = BossZhipinAdapter(profile_dir="_userdata")
    adapter._tab = FakeTab(code=0)

    assert asyncio.run(adapter.is_logged_in()) is True

    adapter._tab = FakeTab(code=7, has_user_data=False)
    assert asyncio.run(adapter.is_logged_in()) is False


def test_boss_login_opens_dedicated_qr_page():
    adapter = BossZhipinAdapter(profile_dir="_userdata")
    tab = LoginPageTab()
    adapter._tab = tab
    checks = iter([False, True, True])

    async def is_logged_in():
        return next(checks)

    adapter.is_logged_in = is_logged_in
    result = asyncio.run(adapter.ensure_login(max_wait=5))

    assert result.ok
    assert tab.urls == [adapter.home_url, adapter.login_url, adapter.home_url]
