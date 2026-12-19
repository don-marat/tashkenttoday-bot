import os
import re
import html
import json
import time
import base64
import requests
from datetime import datetime, timezone, timedelta
from nacl import encoding, public

WORK_START_HOUR = int(os.getenv("WORK_START_HOUR", "9"))
WORK_END_HOUR = int(os.getenv("WORK_END_HOUR", "21"))
MAX_POSTS_PER_RUN = int(os.getenv("MAX_POSTS_PER_RUN", "3"))
TASHKENT_TZ = timezone(timedelta(hours=5))

THREADS_ENABLED = os.getenv("THREADS_ENABLED", "true").lower() in ("1", "true", "yes")
SOURCE_CHANNEL = os.getenv("SOURCE_CHANNEL", "@tashkenttodayuz")
THREADS_USER_ID = os.getenv("THREADS_USER_ID", "27092394720363294")
THREADS_TOKEN = os.getenv("THREADS_TOKEN")

POSTED_FILE = os.getenv("POSTED_FILE", "posted_ids.json")
TOKEN_STATE_FILE = "token_state.json"
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
GH_SECRETS_TOKEN = os.getenv("GH_SECRETS_TOKEN")
GITHUB_REPO = os.getenv("GITHUB_REPO", "don-marat/tashkenttoday-bot")

POSTED_IDS = set()
if os.path.exists(POSTED_FILE):
    try:
        with open(POSTED_FILE, "r", encoding="utf-8") as f:
            POSTED_IDS = set(json.load(f))
    except Exception as e:
        print(f"posted_ids read error: {e}")

print(f"Now Tashkent: {datetime.now(TASHKENT_TZ):%Y-%m-%d %H:%M:%S}")
print(f"POSTED_IDS len {len(POSTED_IDS)} max {max(POSTED_IDS) if POSTED_IDS else '-'}")
print(f"THREADS_TOKEN={'yes' if THREADS_TOKEN else 'NO'}")
print(f"GH_SECRETS_TOKEN={'yes' if GH_SECRETS_TOKEN else 'NO'}")

def github_headers(token):
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.【entity-github¦canonical_name=GitHub】+json",
        "X-【entity-GitHub¦canonical_name=GitHub】-Api-Version": "2022-11-28",
    }

def push_file_to_github(path, content):
    if not GITHUB_TOKEN:
        print(f"No GITHUB_TOKEN, {path} не отправлен")
        return False
    try:
        url = f"https://api.github.com/repos/{GITHUB_REPO}/contents/{path}"
        headers = github_headers(GITHUB_TOKEN)
        r = requests.get(url, headers=headers, timeout=10)
        sha = r.json().get("sha") if r.status_code == 200 else None
        data = {
            "message": f"Update {path}",
            "content": base64.b64encode(content.encode()).decode(),
            "branch": "main",
        }
        if sha:
            data["sha"] = sha
        r = requests.put(url, headers=headers, json=data, timeout=15)
        print(f"【entity-GitHub¦canonical_name=GitHub】 push {path}: {r.status_code}")
        return r.status_code in (200, 201)
    except Exception as e:
        print(f"【entity-GitHub¦canonical_name=GitHub】 push {path} error: {repr(e)}")
        return False

def update_github_secret(name, value):
    if not GH_SECRETS_TOKEN:
        print("ERROR: No GH_SECRETS_TOKEN, секрет обновить нельзя")
        return False
    try:
        headers = github_headers(GH_SECRETS_TOKEN)
        key_url = f"https://api.github.com/repos/{GITHUB_REPO}/actions/secrets/public-key"
        r = requests.get(key_url, headers=headers, timeout=15)
        print(f"【entity-GitHub¦canonical_name=GitHub】 public-key: {r.status_code}")
        if r.status_code != 200:
            print(r.text[:500])
            return False

        key_data = r.json()
        public_key = public.PublicKey(
            key_data["key"].encode("utf-8"),
            encoding.Base64Encoder(),
        )
        encrypted = public.SealedBox(public_key).encrypt(value.encode("utf-8"))
        encrypted_value = base64.b64encode(encrypted).decode("utf-8")

        secret_url = f"https://api.github.com/repos/{GITHUB_REPO}/actions/secrets/{name}"
        r = requests.put(
            secret_url,
            headers=headers,
            json={
                "encrypted_value": encrypted_value,
                "key_id": key_data["key_id"],
            },
            timeout=15,
        )
        print(f"【entity-GitHub¦canonical_name=GitHub】 update secret {name}: {r.status_code} {r.text[:300]}")
        return r.status_code in (201, 204)
    except Exception as e:
        print(f"Update secret error: {repr(e)}")
        return False

def refresh_threads_token_if_needed():
    global THREADS_TOKEN

    if not THREADS_TOKEN:
        print("ERROR: No THREADS_TOKEN")
        return

    now = datetime.now(timezone.utc)
    last_refresh = None

    if os.path.exists(TOKEN_STATE_FILE):
        try:
            with open(TOKEN_STATE_FILE, "r", encoding="utf-8") as f:
                state = json.load(f)
            last_refresh = datetime.fromisoformat(state["last_refresh"])
        except Exception as e:
            print(f"token_state read error: {e}")

    if last_refresh and now - last_refresh < timedelta(days=7):
        print(f"Threads token refresh не нужен, последнее продление: {last_refresh}")
        return

    print("Продлеваем Threads token...")
    try:
        r = requests.get(
            "https://graph.threads.net/refresh_access_token",
            params={
                "grant_type": "th_refresh_token",
                "access_token": THREADS_TOKEN,
            },
            timeout=20,
        )
        print(f"Threads refresh: {r.status_code}")

        if r.status_code != 200:
            print(r.text[:500])
            state = {"last_refresh": now.isoformat()}
            with open(TOKEN_STATE_FILE, "w", encoding="utf-8") as f:
                json.dump(state, f)
            push_file_to_github(TOKEN_STATE_FILE, json.dumps(state))
            return

        data = r.json()
        new_token = data.get("access_token")
        expires_in = data.get("expires_in")

        if not new_token:
            print(f"Threads refresh: нет access_token в ответе {str(data)[:300]}")
            return

        print(f"Threads token продлён, expires_in={expires_in}")

        if update_github_secret("THREADS_TOKEN", new_token):
            THREADS_TOKEN = new_token
            state = {"last_refresh": now.isoformat()}
            with open(TOKEN_STATE_FILE, "w", encoding="utf-8") as f:
                json.dump(state, f)
            push_file_to_github(TOKEN_STATE_FILE, json.dumps(state))
            print("Новый THREADS_TOKEN сохранён в GitHub Secrets")
        else:
            THREADS_TOKEN = new_token
            print("WARNING: токен продлён, но секрет не обновлён")

    except Exception as e:
        print(f"Threads refresh error: {repr(e)}")

def save_posted_id(mid):
    POSTED_IDS.add(mid)
    with open(POSTED_FILE, "w", encoding="utf-8") as f:
        json.dump(sorted(POSTED_IDS)[-1000:], f)
    print(f"ID {mid} сохранен, всего {len(POSTED_IDS)}")

def is_working_hours():
    return WORK_START_HOUR <= datetime.now(TASHKENT_TZ).hour < WORK_END_HOUR

SKIP_KEYWORDS = [
    "фото недели", "фото дня", "фото месяца",
    "фото от подписчика", "ретро фото", "архивное фото",
    "доброе утро",
]

def should_skip(text):
    low = (text or "").lower()
    if any(keyword in low for keyword in SKIP_KEYWORDS):
        return True
    if "место:" in low and "автор:" in low:
        return True
    return low.strip().startswith("место:")

def format_text_threads(text, mid):
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n+", text.strip()) if p.strip()]
    if not paragraphs:
        return ""

    title = paragraphs[0]
    first = paragraphs[1] if len(paragraphs) > 1 else ""
    channel = SOURCE_CHANNEL.replace("@", "").strip()
    more = f"Подробнее: t.me/{channel}/{mid}"

    result = f"{title}\n\n{first}\n\n{more}" if first else f"{title}\n\n{more}"
    if len(result) <= 500:
        return result

    allowed = 500 - len(title) - len(more) - 4
    if first and allowed > 80:
        result = f"{title}\n\n{first[:allowed].rsplit(' ', 1)[0]}...\n\n{more}"
        if len(result) <= 500:
            return result

    result = f"{title}\n\n{more}"
    if len(result) <= 500:
        return result

    return f"{title[:500 - len(more) - 5].rsplit(' ', 1)[0]}...\n\n{more}"

def upload_to_public_host(tg_url):
    try:
        r = requests.get(tg_url, timeout=15)
        if r.status_code != 200 or len(r.content) < 1000:
            return tg_url
        data = r.content
    except Exception:
        return tg_url

    for endpoint, files, payload in [
        ("https://0x0.st", {"file": ("image.jpg", data, "image/jpeg")}, None),
        (
            "https://catbox.moe/user/api.php",
            {"fileToUpload": ("image.jpg", data, "image/jpeg")},
            {"reqtype": "fileupload"},
        ),
    ]:
        try:
            r = requests.post(endpoint, files=files, data=payload, timeout=15)
            print(f"Image upload {endpoint}: {r.status_code} {r.text[:150]}")
            if r.status_code == 200 and r.text.strip().startswith("https://"):
                return r.text.strip()
        except Exception as e:
            print(f"Image upload error: {repr(e)}")

    return tg_url

def post_to_threads(text, tg_img=None, pub_img=None):
    if not THREADS_ENABLED or not THREADS_TOKEN:
        print("ERROR: Threads disabled or no token")
        return None

    create_url = f"https://graph.threads.net/v1.0/{THREADS_USER_ID}/threads"
    publish_url = f"https://graph.threads.net/v1.0/{THREADS_USER_ID}/threads_publish"

    payloads = []
    image_url = pub_img or tg_img
    if image_url:
        payloads.append({
            "media_type": "IMAGE",
            "text": text,
            "image_url": image_url,
            "access_token": THREADS_TOKEN,
        })
    payloads.append({
        "media_type": "TEXT",
        "text": text,
        "access_token": THREADS_TOKEN,
    })

    for payload in payloads:
        try:
            r = requests.post(create_url, data=payload, timeout=20)
            print(f"Threads create {payload['media_type']}: {r.status_code} {r.text[:500]}")
            try:
                creation_id = r.json().get("id")
            except Exception:
                creation_id = None
            if not creation_id:
                continue

            time.sleep(4 if payload["media_type"] == "IMAGE" else 2)
            r2 = requests.post(
                publish_url,
                data={"creation_id": creation_id, "access_token": THREADS_TOKEN},
                timeout=20,
            )
            print(f"Threads publish: {r2.status_code} {r2.text[:500]}")
            if r2.status_code == 200 and r2.json().get("id"):
                return r2.json()
        except Exception as e:
            print(f"Threads request error: {repr(e)}")

    return None

def fetch_last_channel_posts(n=20):
    channel = SOURCE_CHANNEL.replace("@", "").strip()
    r = requests.get(
        f"https://t.me/s/{channel}",
        timeout=15,
        headers={"User-Agent": "Mozilla/5.0"},
    )
    print(f"t.me/s status: {r.status_code}")
    if r.status_code != 200:
        return []

    posts = []
    wraps = re.split(r'<div class="tgme_widget_message_wrap[^"]*">', r.text)

    for wrap in wraps:
        match = re.search(rf'data-post="{re.escape(channel)}/(\d+)"', wrap)
        if not match:
            continue

        is_video = bool(re.search(
            r"tgme_widget_message_video_(?:wrap|player)|"
            r'class="[^"]*tgme_widget_message_video[^"]*"|'
            r"<video[^>]+src=",
            wrap,
            re.IGNORECASE,
        ))

        text_match = (
            re.search(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', wrap, re.DOTALL)
            or re.search(r'<div class="tgme_widget_message_caption[^"]*"[^>]*>(.*?)</div>', wrap, re.DOTALL)
        )

        text = ""
        if text_match:
            raw = re.sub(r"<br\s*/?>", "\n", text_match.group(1))
            text = html.unescape(re.sub(r"<[^>]+>", "", raw)).strip()

        photo_match = re.search(r"background-image:url\('(.*?)'\)", wrap)
        photo = photo_match.group(1).replace("\\", "") if photo_match else None
        if photo and photo.startswith("//"):
            photo = "https:" + photo

        posts.append({
            "id": int(match.group(1)),
            "text": text,
            "photo": photo,
            "is_video": is_video,
        })

    return sorted(posts, key=lambda x: x["id"], reverse=True)[:n]

def push_posted():
    with open(POSTED_FILE, "r", encoding="utf-8") as f:
        push_file_to_github(POSTED_FILE, f.read())

def main():
    refresh_threads_token_if_needed()

    if not is_working_hours():
        print(f"Вне графика {WORK_START_HOUR}-{WORK_END_HOUR}, skip")
        return

    posts = fetch_last_channel_posts(20)
    print(f"Fetched {len(posts)} posts: {[p['id'] for p in posts]}")
    if not posts:
        return

    if len(POSTED_IDS) == 0:
        for post in posts:
            save_posted_id(post["id"])
        push_posted()
        print("Bootstrap: старые ID сохранены без публикации")
        return

    added = skipped_video = skipped_photo = 0
    changed = False

    for post in reversed(posts):
        if added >= MAX_POSTS_PER_RUN:
            print(f"Лимит {MAX_POSTS_PER_RUN} поста за запуск достигнут")
            break

        mid = post["id"]
        raw_text = post["text"] or ""

        if mid in POSTED_IDS:
            continue

        if post.get("is_video"):
            print(f"{mid}: SKIP VIDEO")
            save_posted_id(mid)
            skipped_video += 1
            changed = True
            continue

        if len(raw_text) < 5 or "pinned a" in raw_text.lower():
            print(f"{mid}: SKIP empty/pinned")
            save_posted_id(mid)
            changed = True
            continue

        if should_skip(raw_text):
            print(f"{mid}: SKIP PHOTO_WEEK {raw_text[:80]}")
            save_posted_id(mid)
            skipped_photo += 1
            changed = True
            continue

        text = format_text_threads(raw_text, mid)
        public_image = upload_to_public_host(post["photo"]) if post.get("photo") else None

        print(f"{mid}: Posting photo={bool(post.get('photo'))}")
        result = post_to_threads(text, post.get("photo"), public_image)

        if result and result.get("id"):
            save_posted_id(mid)
            added += 1
            changed = True
            time.sleep(2)
        else:
            print(f"{mid}: FAILED, ID не сохраняем")

    if changed:
        push_posted()

    print(f"Done added {added} skipped_video {skipped_video} skipped_photo {skipped_photo}")

if __name__ == "__main__":
    main()
