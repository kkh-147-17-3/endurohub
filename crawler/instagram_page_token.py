"""Issue and validate one Meta Page token for the existing Instagram crawler."""
import argparse
from datetime import datetime, timezone
import getpass
from io import StringIO
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
from zoneinfo import ZoneInfo

from dotenv import dotenv_values
import requests

from .instagram_client import InstagramClient, InstagramError

_ENV = Path(__file__).resolve().parents[1] / ".env"
_TOKEN = re.compile(r"[A-Za-z0-9._~-]{1,4096}")
_SETTING = re.compile(r"(?m)^([ \t]*(?:export[ \t]+)?INSTAGRAM_ACCESS_TOKEN[ \t]*=[ \t]*)([^\r\n]*)")


def _get(session: requests.Session, path: str, **params: str) -> dict:
    try:
        response = session.get(f"https://graph.facebook.com/v27.0/{path}", params=params,
                               allow_redirects=False, timeout=(5, 15))
        data = response.json()
    except (ValueError, requests.RequestException):
        # Never display a URL, token or the upstream exception.
        raise InstagramError("Meta 토큰 검증 응답을 읽을 수 없습니다.") from None
    if not isinstance(data, dict) or response.status_code != 200 or "error" in data:
        error = data.get("error") if isinstance(data, dict) else None
        code = error.get("code") if isinstance(error, dict) else None
        detail = f" (Meta 코드 {code})" if type(code) is int else ""
        raise InstagramError("Meta 페이지 토큰 요청 실패" + detail)
    return data


def _save(path: Path, original: str, token: str) -> None:
    lines = list(_SETTING.finditer(original))
    if len(lines) > 1:
        raise ValueError("INSTAGRAM_ACCESS_TOKEN 설정이 중복되어 있습니다.")
    if lines:
        match = lines[0]
        tail = re.search(r"[ \t]+#.*$", match[2])
        value = token + (tail[0] if tail else "")
        result = original[:match.start(2)] + value + original[match.end(2):]
    else:
        newline = "\r\n" if "\r\n" in original else "\n"
        separator = "" if not original or original.endswith("\n") else newline
        result = original + separator + "INSTAGRAM_ACCESS_TOKEN=" + token + newline
    previous = dotenv_values(stream=StringIO(original), interpolate=False)
    if dotenv_values(stream=StringIO(result), interpolate=False) != {**previous, "INSTAGRAM_ACCESS_TOKEN": token}:
        raise ValueError("다른 설정이 변경될 수 있어 저장을 중단했습니다.")
    stream = tempfile.NamedTemporaryFile(dir=path.parent, prefix=".env-", delete=False)
    stage = Path(stream.name)
    try:
        with stream:
            stream.write(result.encode())
            stream.flush()
            os.fsync(stream.fileno())
        # Windows requires the temporary file to be closed before replacing or deleting it.
        if path.is_symlink() or path.read_bytes() != original.encode():
            raise ValueError("검증하는 동안 .env가 변경되었습니다.")
        os.replace(stage, path)
    finally:
        stage.unlink(missing_ok=True)


def install(env_path: Path, page_id: str, user_token: str) -> int:
    """Keep the long-lived developer user token in memory for this exchange only."""
    if not stat.S_ISREG(env_path.lstat().st_mode):
        raise ValueError("프로젝트의 일반 .env 파일이 필요합니다.")
    original = env_path.read_bytes().decode()
    ig_id = dotenv_values(stream=StringIO(original), interpolate=False).get("INSTAGRAM_IG_USER_ID") or ""
    if not all(re.fullmatch(r"[0-9]{1,64}", item) for item in (page_id, ig_id)):
        raise ValueError("Facebook 페이지 ID와 INSTAGRAM_IG_USER_ID를 확인해 주세요.")
    if not _TOKEN.fullmatch(user_token):
        raise ValueError("장기 사용자 토큰 형식을 확인해 주세요.")
    with requests.Session() as session:
        session.trust_env = False
        session.headers["Authorization"] = f"Bearer {user_token}"
        page = _get(session, page_id, fields="id,instagram_business_account{id},access_token")
        account = page.get("instagram_business_account")
        if page.get("id") != page_id or not isinstance(account, dict) or account.get("id") != ig_id:
            raise InstagramError("페이지에 연결된 Instagram 계정이 설정과 다릅니다.")
        token = page.get("access_token")
        if not isinstance(token, str) or not _TOKEN.fullmatch(token) or token == user_token:
            raise InstagramError("페이지 액세스 토큰을 발급받지 못했습니다.")
        info = _get(session, "debug_token", input_token=token).get("data")
        if (not isinstance(info, dict) or info.get("is_valid") is not True or info.get("type") != "PAGE"
                or type(info.get("expires_at")) is not int or info["expires_at"] != 0
                or info.get("profile_id", page_id) != page_id):
            raise InstagramError("만료일 없는 유효한 대상 페이지 토큰인지 확인할 수 없습니다.")
        expires = info.get("data_access_expires_at", 0)
        if type(expires) is not int or (expires and expires <= datetime.now(timezone.utc).timestamp()):
            raise InstagramError("페이지 토큰의 데이터 접근 기간을 확인해 주세요.")
    # Test the real media edge with a watched organizer, using only the Page token.
    client = InstagramClient(token, ig_id)
    client.fetch_posts("runkorea", datetime(2000, 1, 1, tzinfo=timezone.utc), limit=1)
    _save(env_path, original, token)
    return expires


def main() -> int:
    parser = argparse.ArgumentParser(description="무기한 페이지 토큰 발급 및 검증 후 로컬 .env 갱신")
    parser.add_argument("--page-id", required=True, help="Facebook 페이지의 Graph API ID")
    args = parser.parse_args()
    if not sys.stdin.isatty():
        parser.error("토큰은 터미널에서 직접 입력하세요.")
    try:
        expires = install(_ENV, args.page_id, getpass.getpass("Meta 장기 사용자 토큰 (입력 숨김) ").strip())
    except (InstagramError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except (OSError, EOFError):
        print("입력 또는 .env 저장 오류", file=sys.stderr)
        return 1
    print("페이지 토큰 만료일 없음 · Business Discovery 조회 성공 · 로컬 .env 갱신 완료")
    if expires:
        print("데이터 접근 만료 예정일", datetime.fromtimestamp(expires, ZoneInfo("Asia/Seoul")).date())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
