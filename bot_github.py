import os
import re
import html
import json
import time
import base64
import requests
from datetime import datetime, timezone, timedelta

WORK_START_HOUR = int(os.getenv("WORK_START_HOUR", "9"))
WORK_END_HOUR = int(os.getenv("WORK_END_HOUR", "21"))
TASHKENT_TZ = timezone(timedelta(hours=5))

THREADS_ENABLED = os.getenv("THREADS_ENABLED", "true").lower() in ("1", "true", "yes")
SOURCE_CHANNEL = os.getenv("SOURCE_CHANNEL", "@tashkenttodayuz")
THREADS_USER_ID = os.getenv("THREADS_USER_ID", "27092394720363294")
THREADS_TOKEN = os.getenv("THREADS_TOKEN")

POSTED_FILE = os.getenv("POSTED_FILE", "posted_ids.json")
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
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
print(f"THREADS_ENABLED={THREADS_ENABLED}")
print(f"THREADS_TOKEN={'yes' if THREADS_TOKEN else 'NO'}")
print(f"GITHUB_TOKEN={'yes' if GITHUB_TOKEN else 'NO'}")

def save_posted_id(mid):
    POSTED_IDS.add(mid)
    with open(POSTED_FILE, "w", encoding="utf-8") as f:
        json.dump(sorted(POSTED_IDS)[-1000:], f)
    print(f"ID {mid} сохранен, всего {len(POSTED_IDS)}")

def is_already_posted(mid):
    return mid in POSTED_IDS

def is_working_hours():
    now = datetime.now(TASHKENT_TZ)
    return WORK_START_HOUR <= now.hour < WORK_END_HOUR

SKIP_KEYWORDS = [
    "фото недели",
    "фото дня",
    "фото месяца",
    "фото от подписчика",
    "ретро фото",
    "архивное фото",
    "доброе утро",
]

def should_skip(text):
    if not text:
        return False

    low = text.lower()

    for keyword in SKIP_KEYWORDS:
        if keyword in low:
            print(f"SKIP по ключевому слову: {keyword}")
            return True

    if "место:" in low and "автор:" in low:
        print("SKIP по правилу Место + Автор")
        return True

    if low.strip().startswith("место:"):
        print("SKIP по началу Место:")
        return True

    return False

def format_text_threads(text, mid, with_link=True):
    text = text.strip()
    paragraphs = [
        p.strip()
        for p in re.split(r"\n\s*\n+", text)
        if p.strip()
    ]

    if not paragraphs:
        return ""

    title = paragraphs[0]
    first = paragraphs[1] if len(paragraphs) > 1 else ""

    clean_channel = SOURCE_CHANNEL.replace("@", "").strip()
    more = f"Подробнее: t.me/{clean_channel}/{mid}"
    limit = 500

    if not with_link:
        result = f"{title}\n\n{first}" if first else title
        if len(result) > limit:
            result = result[:limit - 3].rsplit(" ", 1)[0] + "..."
        return result

    result = (
        f"{title}\n\n{first}\n\n{more}"
        if first
        else f"{title}\n\n{more}"
    )

    if len(result) <= limit:
        return result

    allowed = limit - len(title) - len(more) - 4

    if first and allowed > 80:
        cut = first[:allowed].rsplit(" ", 1)[0] + "..."
        result = f"{title}\n\n{cut}\n\n{more}"
        if len(result) <= limit:
            return result

    result = f"{title}\n\n{more}"
    if len(result) <= limit:
        return result

    allowed_title = limit - len(more) - 5
    title_cut = title[:allowed_title].rsplit(" ", 1)[0] + "..."
    return f"{title_cut}\n\n{more}"

def upload_to_public_host(tg_url, filename="image.jpg", mime="image/jpeg"):
    try:
        response = requests.get(tg_url, timeout=15)
        if response.status_code != 200 or len(response.content) < 1000:
            print(f"Image download failed: {response.status_code}")
            return tg_url
        data = response.content
    except Exception as e:
        print(f"Image download error: {repr(e)}")
        return tg_url

    # 0x0.st
    try:
        response = requests.post(
            "https://0x0.st",
            files={"file": (filename, data, mime)},
            timeout=15,
        )
        print(f"0x0.st upload: {response.status_code} {response.text[:200]}")
        if response.status_code == 200 and response.text.strip().startswith("https://"):
            return response.text.strip()
    except Exception as e:
        print(f"0x0.st error: {repr(e)}")

    # catbox.moe
    try:
        response = requests.post(
            "https://catbox.moe/user/api.php",
            data={"reqtype": "fileupload"},
            files={"fileToUpload": (filename, data, mime)},
            timeout=15,
        )
        print(f"catbox upload: {response.status_code} {response.text[:200]}")
        if response.status_code == 200 and response.text.strip().startswith("https://"):
            return response.text.strip()
    except Exception as e:
        print(f"catbox error: {repr(e)}")

    return tg_url

def post_to_threads(text, tg_img=None, pub_img=None):
    if not THREADS_ENABLED:
        print("ERROR: Threads disabled")
        return None

    if not THREADS_TOKEN:
        print("ERROR: No THREADS_TOKEN")
        return None

    if not THREADS_USER_ID:
        print("ERROR: No THREADS_USER_ID")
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
            response = requests.post(create_url, data=payload, timeout=20)
            print(
                f"Threads create {payload['media_type']}: "
                f"{response.status_code} {response.text[:500]}"
            )

            try:
                creation_id = response.json().get("id")
            except Exception:
                creation_id = None

            if not creation_id:
                continue

            time.sleep(4 if payload["media_type"] == "IMAGE" else 2)

            publish_response = requests.post(
                publish_url,
                data={
                    "creation_id": creation_id,
                    "access_token": THREADS_TOKEN,
                },
                timeout=20,
            )

            print(
                f"Threads publish: "
                f"{publish_response.status_code} {publish_response.text[:500]}"
            )

            if publish_response.status_code == 200:
                try:
                    result = publish_response.json()
                except Exception:
                    result = None

                if result and result.get("id"):
                    return result

        except Exception as e:
            print(f"Threads request error: {repr(e)}")

    return None

def fetch_last_channel_posts(n=20):
    clean_channel = SOURCE_CHANNEL.replace("@", "").strip()
    url = f"https://t.me/s/{clean_channel}"

    try:
        response = requests.get(
            url,
            timeout=15,
            headers={"User-Agent": "Mozilla/5.0"},
        )
        print(f"t.me/s status: {response.status_code}")

        if response.status_code != 200:
            return []

        wraps = re.split(
            r'<div class="tgme_widget_message_wrap[^"]*">',
            response.text,
        )

        posts = []

        for wrap in wraps:
            match = re.search(
                rf'data-post="{re.escape(clean_channel)}/(\d+)"',
                wrap,
            )
            if not match:
                continue

            mid = int(match.group(1))

            is_video = bool(re.search(
                r"tgme_widget_message_video_(?:wrap|player)|"
                r'class="[^"]*tgme_widget_message_video[^"]*"|'
                r"<video[^>]+src=",
                wrap,
                re.IGNORECASE,
            ))

            text = ""

            text_match = re.search(
                r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>',
                wrap,
                re.DOTALL,
            )

            if not text_match:
                text_match = re.search(
                    r'<div class="tgme_widget_message_caption[^"]*"[^>]*>(.*?)</div>',
                    wrap,
                    re.DOTALL,
                )

            if text_match:
                raw = text_match.group(1)
                raw = re.sub(r"<br\s*/?>", "\n", raw)
                raw = re.sub(r"<[^>]+>", "", raw)
                text = html.unescape(raw).strip()

            photo = None
            photo_match = re.search(
                r"background-image:url\('(.*?)'\)",
                wrap,
            )

            if photo_match:
                photo = photo_match.group(1).replace("\\", "")
                if photo.startswith("//"):
                    photo = "https:" + photo

            posts.append({
                "id": mid,
                "text": text,
                "photo": photo,
                "is_video": is_video,
            })

        posts = sorted(posts, key=lambda x: x["id"], reverse=True)[:n]
        return posts

    except Exception as e:
        print(f"fetch error: {repr(e)}")
        return []

def push_posted():
    if not GITHUB_TOKEN:
        print("ERROR: No GITHUB_TOKEN, posted_ids не отправлен")
        return

    try:
        url = f"https://api.github.com/repos/{GITHUB_REPO}/contents/{POSTED_FILE}"
        headers = {
            "Authorization": f"token {GITHUB_TOKEN}",
            "Accept": "application/vnd.github.v3+json",
        }

        response = requests.get(url, headers=headers, timeout=10)
        sha = response.json().get("sha") if response.status_code == 200 else None

        with open(POSTED_FILE, "r", encoding="utf-8") as f:
            content = f.read()

        data = {
            "message": f"Update posted_ids {len(POSTED_IDS)}",
            "content": base64.b64encode(content.encode()).decode(),
            "branch": "main",
        }

        if sha:
            data["sha"] = sha

        push_response = requests.put(
            url,
            headers=headers,
            json=data,
            timeout=15,
        )

        print(
            f"GitHub push: {push_response.status_code} "
            f"{push_response.text[:300]}"
        )

    except Exception as e:
        print(f"GitHub push error: {repr(e)}")

def main():
    if not is_working_hours():
        print(f"Вне графика {WORK_START_HOUR}-{WORK_END_HOUR}, skip")
        return

    posts = fetch_last_channel_posts(20)
    print(f"Fetched {len(posts)} posts: {[p['id'] for p in posts]}")

    if not posts:
        print("Посты не найдены")
        return

    # Первый запуск: запоминаем старые посты и не публикуем их пачкой
    if len(POSTED_IDS) == 0:
        for post in posts:
            save_posted_id(post["id"])
        push_posted()
        print("Bootstrap: старые ID сохранены без публикации")
        return

    added = 0
    skipped_video = 0
    skipped_photo = 0
    changed = False

    for post in reversed(posts):
        mid = post["id"]
        raw_text = post["text"] or ""

        if is_already_posted(mid):
            print(f"{mid}: already posted")
            continue

        if post.get("is_video"):
            print(f"{mid}: SKIP VIDEO")
            save_posted_id(mid)
            skipped_video += 1
            changed = True
            continue

        if len(raw_text) < 5:
            print(f"{mid}: SKIP empty")
            save_posted_id(mid)
            changed = True
            continue

        if "pinned a photo" in raw_text.lower() or "pinned a video" in raw_text.lower():
            print(f"{mid}: SKIP pinned")
            save_posted_id(mid)
            changed = True
            continue

        if should_skip(raw_text):
            print(f"{mid}: SKIP PHOTO_WEEK {raw_text[:80]}")
            save_posted_id(mid)
            skipped_photo += 1
            changed = True
            continue

        threads_text = format_text_threads(raw_text, mid, with_link=True)

        public_image = None
        if post.get("photo"):
            public_image = upload_to_public_host(post["photo"])

        print(f"{mid}: Posting photo={bool(post.get('photo'))}")
        print(threads_text[:200])

        result = post_to_threads(
            threads_text,
            tg_img=post.get("photo"),
            pub_img=public_image,
        )

        if result and result.get("id"):
            save_posted_id(mid)
            added += 1
            changed = True
            time.sleep(2)
        else:
            print(f"{mid}: FAILED, ID не сохраняем")

    if changed:
        push_posted()

    print(
        f"Done added {added} "
        f"skipped_video {skipped_video} "
        f"skipped_photo {skipped_photo}"
    )

if __name__ == "__main__":
    main()
