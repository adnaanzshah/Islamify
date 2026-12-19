"""[Block (1) Start : Imports, Constants & YouTubeAPI Init]"""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

import os

BASE_DIR = Path(os.environ.get("OMNICREATOR_WORKSPACE", os.getcwd())).resolve()
CLIENT_SECRET = BASE_DIR / "client_secret.json"
TOKEN_FILE = BASE_DIR / "token.json"
SCOPES = [
    "https://www.googleapis.com/auth/youtube",
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]
IST = timezone(timedelta(hours=5, minutes=30))


class YouTubeAPI:
    """YouTube Data API v3 wrapper for OmniCreator."""

    def __init__(
        self, client_secret: Optional[Path] = None, token_file: Optional[Path] = None
    ) -> None:
        self.client_secret = client_secret or CLIENT_SECRET
        self.token_file = token_file or TOKEN_FILE
        self._service = None
        self.connected = False
        self.last_error = ""
        self._connect()

    def entry_point(self, action: str = "stats", **payload: Any) -> Dict[str, Any]:
        if action == "upload":
            return self.exit_point(**self.upload_video(**payload))
        if action == "audit":
            return self.exit_point(**self.audit_video_status(str(payload["video_id"])))
        if action == "list":
            return self.exit_point(
                videos=self.list_videos(int(payload.get("max_results", 50)))
            )
        return self.exit_point(stats=self.get_channel_stats())

    def exit_point(self, status: str = "ok", **payload: Any) -> Dict[str, Any]:
        return {
            "source": "omnicreator.publishing.platforms.youtube_api",
            "status": status,
            **payload,
        }

    @property
    def service(self) -> Any:
        return self._service

    def _connect(self) -> None:
        try:
            creds: Optional[Credentials] = None
            if self.token_file.exists():
                creds = Credentials.from_authorized_user_file(
                    str(self.token_file), SCOPES
                )
            if not creds or not creds.valid:
                if creds and creds.expired and creds.refresh_token:
                    creds.refresh(Request())
                    self.token_file.write_text(creds.to_json(), encoding="utf-8")
                elif self.client_secret.exists():
                    flow = InstalledAppFlow.from_client_secrets_file(
                        str(self.client_secret), SCOPES
                    )
                    creds = flow.run_local_server(port=0)
                    self.token_file.write_text(creds.to_json(), encoding="utf-8")
                else:
                    self.last_error = "Missing token.json and client_secret.json"
                    self.connected = False
                    return
            self._service = build(
                "youtube", "v3", credentials=creds, cache_discovery=False
            )
            self.connected = True
            self.last_error = ""
        except Exception as exc:
            self.connected = False
            self.last_error = str(exc)

    def ensure_connected(self) -> bool:
        if not self.connected or self._service is None:
            self._connect()
        return self.connected

    """ [Block (1) End : Imports, Constants & YouTubeAPI Init]"""

    """ [Block (2) Start : Channel Stats, Listing, Audits & Playlists]"""

    def get_channel_stats(self) -> Dict[str, Any]:
        if not self.ensure_connected():
            return {
                "connected": False,
                "subscribers": 0,
                "views": 0,
                "videos": 0,
                "title": "",
            }
        try:
            resp = (
                self._service.channels()
                .list(part="snippet,statistics,contentDetails", mine=True)
                .execute()
            )
            items = resp.get("items", [])
            if not items:
                return {
                    "connected": False,
                    "subscribers": 0,
                    "views": 0,
                    "videos": 0,
                    "title": "",
                }
            ch = items[0]
            stats = ch.get("statistics", {})
            return {
                "connected": True,
                "title": ch.get("snippet", {}).get("title", ""),
                "subscribers": int(stats.get("subscriberCount", 0)),
                "views": int(stats.get("viewCount", 0)),
                "videos": int(stats.get("videoCount", 0)),
                "uploads_playlist": ch.get("contentDetails", {})
                .get("relatedPlaylists", {})
                .get("uploads", ""),
            }
        except Exception as exc:
            self.last_error = str(exc)
            return {
                "connected": False,
                "subscribers": 0,
                "views": 0,
                "videos": 0,
                "title": "",
            }

    def list_videos(self, max_results: int = 50) -> List[Dict[str, Any]]:
        if not self.ensure_connected():
            return []
        uploads_id = self.get_channel_stats().get("uploads_playlist")
        if not uploads_id:
            return []
        try:
            pl = (
                self._service.playlistItems()
                .list(
                    part="contentDetails",
                    playlistId=uploads_id,
                    maxResults=min(50, max_results),
                )
                .execute()
            )
            video_ids = [i["contentDetails"]["videoId"] for i in pl.get("items", [])]
            if not video_ids:
                return []
            v_resp = (
                self._service.videos()
                .list(part="snippet,status,statistics", id=",".join(video_ids))
                .execute()
            )
            results: List[Dict[str, Any]] = []
            for v in v_resp.get("items", []):
                snippet, status, v_stats = (
                    v.get("snippet", {}),
                    v.get("status", {}),
                    v.get("statistics", {}),
                )
                publish_at = status.get("publishAt") or ""
                privacy = status.get("privacyStatus", "private")
                results.append(
                    {
                        "id": v["id"],
                        "title": snippet.get("title", ""),
                        "privacy": privacy,
                        "publish_at": publish_at,
                        "published_at": snippet.get("publishedAt", ""),
                        "views": int(v_stats.get("viewCount", 0)),
                        "likes": int(v_stats.get("likeCount", 0)),
                        "url": f"https://www.youtube.com/watch?v={v['id']}",
                        "thumbnail": snippet.get("thumbnails", {})
                        .get("medium", {})
                        .get("url", ""),
                        "is_scheduled": bool(publish_at and privacy == "private"),
                    }
                )
            return results
        except Exception as exc:
            self.last_error = str(exc)
            return []

    def audit_video_status(self, video_id: str) -> Dict[str, Any]:
        if not self.ensure_connected():
            return {"ok": False, "error": self.last_error or "YouTube not connected"}
        try:
            resp = (
                self._service.videos()
                .list(part="status,contentDetails", id=video_id)
                .execute()
            )
            items = resp.get("items") or []
            if not items:
                return {"ok": False, "error": "Video not found"}
            status_obj, cd_obj = (
                items[0].get("status", {}),
                items[0].get("contentDetails", {}),
            )
            reasons: List[str] = []
            if cd_obj.get("licensedContent") is True:
                reasons.append("licensedContent=True (likely Content ID)")
            if status_obj.get("uploadStatus") in ("rejected", "failed"):
                reasons.append(f"uploadStatus={status_obj.get('uploadStatus')}")
            if status_obj.get("rejectionReason"):
                reasons.append(f"rejection={status_obj.get('rejectionReason')}")
            blocked = (cd_obj.get("regionRestriction") or {}).get("blocked")
            if blocked:
                reasons.append(f"regionBlocked={len(blocked)} regions")
            return {
                "ok": True,
                "video_id": video_id,
                "flagged": bool(reasons),
                "reasons": reasons,
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def get_or_create_playlist(
        self, title: str, description: str = ""
    ) -> Optional[str]:
        if not self.ensure_connected():
            return None
        try:
            resp = (
                self._service.playlists()
                .list(part="snippet", mine=True, maxResults=50)
                .execute()
            )
            for item in resp.get("items", []):
                if item["snippet"]["title"].strip().lower() == title.strip().lower():
                    return item["id"]
            created = (
                self._service.playlists()
                .insert(
                    part="snippet,status",
                    body={
                        "snippet": {
                            "title": title,
                            "description": description or title,
                        },
                        "status": {"privacyStatus": "public"},
                    },
                )
                .execute()
            )
            return created["id"]
        except Exception as exc:
            self.last_error = str(exc)
            return None

    def add_to_playlist(self, playlist_id: str, video_id: str) -> bool:
        if not self.ensure_connected() or not playlist_id:
            return False
        try:
            self._service.playlistItems().insert(
                part="snippet",
                body={
                    "snippet": {
                        "playlistId": playlist_id,
                        "resourceId": {"kind": "youtube#video", "videoId": video_id},
                    }
                },
            ).execute()
            return True
        except Exception:
            return False

    def upload_video(
        self,
        video_path: Path,
        title: str,
        description: str,
        tags: List[str],
        mode: str = "unlisted",
        publish_at_ist: Optional[datetime] = None,
        playlist_title: Optional[str] = None,
    ) -> Dict[str, Any]:
        if not self.ensure_connected():
            return {"ok": False, "error": self.last_error or "YouTube not connected"}
        status_body: Dict[str, Any] = {"selfDeclaredMadeForKids": False}
        if mode == "schedule" and publish_at_ist is not None:
            status_body["privacyStatus"] = "private"
            status_body["publishAt"] = publish_at_ist.astimezone(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            )
        else:
            status_body["privacyStatus"] = "public" if mode == "public" else "unlisted"
        body = {
            "snippet": {
                "title": title[:100],
                "description": description[:4900],
                "tags": tags[:30],
                "categoryId": "27",
                "defaultLanguage": "en",
            },
            "status": status_body,
        }
        try:
            media = MediaFileUpload(
                str(video_path), mimetype="video/mp4", resumable=True
            )
            resp = (
                self._service.videos()
                .insert(part="snippet,status", body=body, media_body=media)
                .execute()
            )
            vid_id = resp.get("id", "")
            if playlist_title and vid_id:
                pl_id = self.get_or_create_playlist(playlist_title)
                if pl_id:
                    self.add_to_playlist(pl_id, vid_id)
            return {"ok": True, "video_id": vid_id, "url": f"https://youtu.be/{vid_id}"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def set_video_status(
        self,
        video_id: str,
        privacy: str = "public",
        publish_at_utc: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        if not self.ensure_connected():
            return {"ok": False, "error": self.last_error or "YouTube not connected"}
        try:
            body_status: Dict[str, Any] = {
                "privacyStatus": privacy,
                "selfDeclaredMadeForKids": False,
            }
            if privacy == "private" and publish_at_utc is not None:
                dt_utc = publish_at_utc.astimezone(timezone.utc)
                if dt_utc <= datetime.now(timezone.utc):
                    return {
                        "ok": False,
                        "error": "Schedule time must be in the future (UTC).",
                    }
                body_status["publishAt"] = dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
            resp = (
                self._service.videos()
                .update(part="status", body={"id": video_id, "status": body_status})
                .execute()
            )
            return {
                "ok": True,
                "id": resp.get("id", video_id),
                "status": resp.get("status", {}),
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def delete_video(self, video_id: str) -> Dict[str, Any]:
        if not self.ensure_connected():
            return {"ok": False, "error": self.last_error or "YouTube not connected"}
        try:
            self._service.videos().delete(id=video_id).execute()
            return {"ok": True, "deleted": video_id}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}


""" [Block (2) End : Channel Stats, Listing, Audits & Playlists]"""
