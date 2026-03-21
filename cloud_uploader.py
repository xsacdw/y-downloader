#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
클라우드 업로드 모듈 v5.0
- Google Drive 업로드
- Dropbox 업로드
"""

import os
import json
import threading
from pathlib import Path
from typing import Callable, Optional, List, Dict, Any

from config import Config, Status
from dependencies import deps
import credential_store
from logging_config import get_logger

logger = get_logger(__name__)


# Legacy token file paths (for migration)
_LEGACY_GDRIVE_TOKEN_FILE = Path.home() / ".youtube_downloader_gdrive_token.json"
_LEGACY_DROPBOX_TOKEN_FILE = Path.home() / ".youtube_downloader_dropbox_token.json"


class CloudUploader:
    """클라우드 업로드 관리자"""

    def __init__(self,
                 on_log: Optional[Callable] = None,
                 on_progress: Optional[Callable] = None,
                 on_status: Optional[Callable] = None,
                 on_complete: Optional[Callable] = None):

        self._on_log = on_log or (lambda x: None)
        self._on_progress = on_progress or (lambda x: None)
        self._on_status = on_status or (lambda x: None)
        self._on_complete = on_complete or (lambda ok, fail: None)

        self._cancel = False
        self._lock = threading.Lock()

        # 인증 상태
        self.gdrive_authenticated = False
        self.dropbox_authenticated = False

        # 클라이언트
        self.gdrive_service = None
        self.dropbox_client = None

        # 설정
        self.gdrive_folder_id = None  # 업로드 대상 폴더 ID
        self.dropbox_folder = "/YouTube Downloader"  # 업로드 대상 폴더

        # 저장된 인증 정보 로드
        self._load_saved_auth()
        logger.debug("CloudUploader initialized")
    
    def cancel(self):
        """업로드 취소"""
        self._cancel = True
    
    def _load_saved_auth(self):
        """저장된 인증 정보 로드"""
        # Migrate legacy JSON files to credential_store if they exist
        self._migrate_legacy_tokens()

        # Google Drive
        if deps.has_gdrive:
            try:
                self._init_gdrive_from_token()
            except Exception:
                pass

        # Dropbox
        if deps.has_dropbox:
            try:
                self._init_dropbox_from_token()
            except Exception:
                pass

    def _migrate_legacy_tokens(self):
        """Migrate legacy plaintext JSON token files to credential_store."""
        # Migrate Google Drive token
        if _LEGACY_GDRIVE_TOKEN_FILE.exists():
            try:
                with open(_LEGACY_GDRIVE_TOKEN_FILE, 'r') as f:
                    token_data = json.load(f)
                if credential_store.store_credential("gdrive_token", token_data):
                    _LEGACY_GDRIVE_TOKEN_FILE.unlink()
            except Exception:
                pass

        # Migrate Dropbox token
        if _LEGACY_DROPBOX_TOKEN_FILE.exists():
            try:
                with open(_LEGACY_DROPBOX_TOKEN_FILE, 'r') as f:
                    token_data = json.load(f)
                if credential_store.store_credential("dropbox_token", token_data):
                    _LEGACY_DROPBOX_TOKEN_FILE.unlink()
            except Exception:
                pass
    
    # ========== Google Drive ==========
    
    def _init_gdrive_from_token(self):
        """저장된 토큰으로 Google Drive 초기화"""
        if not deps.has_gdrive:
            return

        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build

        token_data = credential_store.load_credential("gdrive_token")
        if not token_data:
            return

        creds = Credentials.from_authorized_user_info(token_data)

        if creds and creds.valid:
            self.gdrive_service = build('drive', 'v3', credentials=creds)
            self.gdrive_authenticated = True
            self.gdrive_folder_id = token_data.get('folder_id')
    
    def authenticate_gdrive(self, credentials_json: str) -> bool:
        """Google Drive OAuth 인증

        Args:
            credentials_json: Google Cloud Console에서 다운로드한 credentials.json 경로
        """
        if not deps.has_gdrive:
            logger.warning("Google Drive API libraries not installed")
            self._on_log("Google Drive API 라이브러리가 설치되지 않았습니다.")
            self._on_log("설치: pip install google-auth google-auth-oauthlib google-api-python-client")
            return False

        logger.info("Authenticating Google Drive with credentials: {}", credentials_json)
        try:
            from google.oauth2.credentials import Credentials
            from google_auth_oauthlib.flow import InstalledAppFlow
            from googleapiclient.discovery import build

            SCOPES = ['https://www.googleapis.com/auth/drive.file']

            flow = InstalledAppFlow.from_client_secrets_file(credentials_json, SCOPES)
            creds = flow.run_local_server(port=0)

            # 서비스 생성
            self.gdrive_service = build('drive', 'v3', credentials=creds)
            self.gdrive_authenticated = True

            # 토큰 저장
            token_data = json.loads(creds.to_json())
            credential_store.store_credential("gdrive_token", token_data)

            logger.info("Google Drive authentication successful")
            self._on_log("Google Drive 인증 성공")
            return True

        except Exception as e:
            logger.error("Google Drive authentication failed: {}", e)
            self._on_log(f"Google Drive 인증 실패: {e}")
            return False
    
    def set_gdrive_folder(self, folder_id: str):
        """Google Drive 업로드 폴더 설정"""
        self.gdrive_folder_id = folder_id

        # 토큰에 폴더 ID 저장
        token_data = credential_store.load_credential("gdrive_token")
        if token_data:
            token_data['folder_id'] = folder_id
            credential_store.store_credential("gdrive_token", token_data)
    
    def upload_to_gdrive(self, filepath: str) -> Optional[str]:
        """Google Drive에 파일 업로드

        Returns:
            업로드된 파일의 웹 링크 또는 None
        """
        if not self.gdrive_authenticated or not self.gdrive_service:
            logger.warning("Google Drive upload skipped: not authenticated")
            self._on_log("Google Drive 인증이 필요합니다.")
            return None

        logger.info("Uploading to Google Drive: {}", filepath)
        try:
            from googleapiclient.http import MediaFileUpload

            filename = os.path.basename(filepath)

            file_metadata = {'name': filename}
            if self.gdrive_folder_id:
                file_metadata['parents'] = [self.gdrive_folder_id]

            media = MediaFileUpload(filepath, resumable=True)

            file = self.gdrive_service.files().create(
                body=file_metadata,
                media_body=media,
                fields='id, webViewLink'
            ).execute()

            link = file.get('webViewLink', '')
            logger.info("Google Drive upload successful: {} -> {}", filename, link)
            self._on_log(f"  ☁️ Google Drive 업로드: {filename}")
            return link

        except Exception as e:
            logger.error("Google Drive upload failed for {}: {}", filepath, e)
            self._on_log(f"  Google Drive 업로드 실패: {e}")
            return None
    
    # ========== Dropbox ==========
    
    def _init_dropbox_from_token(self):
        """저장된 토큰으로 Dropbox 초기화"""
        if not deps.has_dropbox:
            return

        import dropbox

        token_data = credential_store.load_credential("dropbox_token")
        if not token_data:
            return

        access_token = token_data.get('access_token')
        if access_token:
            self.dropbox_client = dropbox.Dropbox(access_token)
            self.dropbox_authenticated = True
            self.dropbox_folder = token_data.get('folder', self.dropbox_folder)
    
    def authenticate_dropbox(self, access_token: str) -> bool:
        """Dropbox 액세스 토큰으로 인증

        Args:
            access_token: Dropbox App Console에서 생성한 액세스 토큰
        """
        if not deps.has_dropbox:
            logger.warning("Dropbox SDK not installed")
            self._on_log("Dropbox 라이브러리가 설치되지 않았습니다.")
            self._on_log("설치: pip install dropbox")
            return False

        logger.info("Authenticating Dropbox")
        try:
            import dropbox

            self.dropbox_client = dropbox.Dropbox(access_token)

            # 연결 테스트
            self.dropbox_client.users_get_current_account()
            self.dropbox_authenticated = True

            # 토큰 저장
            token_data = {
                'access_token': access_token,
                'folder': self.dropbox_folder
            }
            credential_store.store_credential("dropbox_token", token_data)

            logger.info("Dropbox authentication successful")
            self._on_log("Dropbox 인증 성공")
            return True

        except Exception as e:
            logger.error("Dropbox authentication failed: {}", e)
            self._on_log(f"Dropbox 인증 실패: {e}")
            return False
    
    def set_dropbox_folder(self, folder: str):
        """Dropbox 업로드 폴더 설정"""
        if not folder.startswith('/'):
            folder = '/' + folder
        self.dropbox_folder = folder

        # 토큰에 폴더 저장
        token_data = credential_store.load_credential("dropbox_token")
        if token_data:
            token_data['folder'] = folder
            credential_store.store_credential("dropbox_token", token_data)
    
    def upload_to_dropbox(self, filepath: str) -> Optional[str]:
        """Dropbox에 파일 업로드

        Returns:
            업로드된 파일의 공유 링크 또는 None
        """
        if not self.dropbox_authenticated or not self.dropbox_client:
            logger.warning("Dropbox upload skipped: not authenticated")
            self._on_log("Dropbox 인증이 필요합니다.")
            return None

        logger.info("Uploading to Dropbox: {}", filepath)
        
        try:
            import dropbox
            
            filename = os.path.basename(filepath)
            dropbox_path = f"{self.dropbox_folder}/{filename}"
            
            with open(filepath, 'rb') as f:
                file_size = os.path.getsize(filepath)
                
                # 150MB 이상은 청크 업로드
                CHUNK_SIZE = 4 * 1024 * 1024  # 4MB
                
                if file_size <= CHUNK_SIZE:
                    self.dropbox_client.files_upload(
                        f.read(),
                        dropbox_path,
                        mode=dropbox.files.WriteMode.overwrite
                    )
                else:
                    # 청크 업로드
                    upload_session = self.dropbox_client.files_upload_session_start(
                        f.read(CHUNK_SIZE)
                    )
                    cursor = dropbox.files.UploadSessionCursor(
                        session_id=upload_session.session_id,
                        offset=f.tell()
                    )
                    
                    while f.tell() < file_size:
                        if self._cancel:
                            return None
                        
                        remaining = file_size - f.tell()
                        if remaining <= CHUNK_SIZE:
                            self.dropbox_client.files_upload_session_finish(
                                f.read(remaining),
                                cursor,
                                dropbox.files.CommitInfo(
                                    path=dropbox_path,
                                    mode=dropbox.files.WriteMode.overwrite
                                )
                            )
                        else:
                            self.dropbox_client.files_upload_session_append_v2(
                                f.read(CHUNK_SIZE),
                                cursor
                            )
                            cursor.offset = f.tell()
            
            # 공유 링크 생성
            try:
                link = self.dropbox_client.sharing_create_shared_link_with_settings(
                    dropbox_path
                ).url
            except Exception:
                link = dropbox_path
            
            logger.info("Dropbox upload successful: {} -> {}", filename, link)
            self._on_log(f"  ☁️ Dropbox 업로드: {filename}")
            return link

        except Exception as e:
            logger.error("Dropbox upload failed for {}: {}", filepath, e)
            self._on_log(f"  Dropbox 업로드 실패: {e}")
            return None
    
    # ========== 통합 업로드 ==========
    
    def upload_files(self, filepaths: List[str], service: str) -> Dict[str, str]:
        """여러 파일 업로드
        
        Args:
            filepaths: 업로드할 파일 경로 목록
            service: "Google Drive" 또는 "Dropbox"
        
        Returns:
            {파일경로: 업로드 링크} 딕셔너리
        """
        self._cancel = False
        results = {}
        
        total = len(filepaths)
        ok_count = 0
        fail_count = 0
        
        for idx, filepath in enumerate(filepaths, 1):
            if self._cancel:
                break
            
            if not os.path.exists(filepath):
                continue
            
            self._on_status(f"[{idx}/{total}] 업로드: {os.path.basename(filepath)}")
            self._on_progress((idx / total) * 100)
            
            link = None
            if service == "Google Drive":
                link = self.upload_to_gdrive(filepath)
            elif service == "Dropbox":
                link = self.upload_to_dropbox(filepath)
            
            if link:
                results[filepath] = link
                ok_count += 1
            else:
                fail_count += 1
        
        logger.info("Cloud upload batch finished: success={}, failed={}", ok_count, fail_count)
        self._on_complete(ok_count, fail_count)
        return results

    def get_status(self) -> Dict[str, Any]:
        """클라우드 서비스 상태 반환"""
        return {
            'gdrive': {
                'available': deps.has_gdrive,
                'authenticated': self.gdrive_authenticated,
                'folder_id': self.gdrive_folder_id
            },
            'dropbox': {
                'available': deps.has_dropbox,
                'authenticated': self.dropbox_authenticated,
                'folder': self.dropbox_folder
            }
        }
    
    def disconnect(self, service: str):
        """클라우드 서비스 연결 해제"""
        if service == "Google Drive":
            self.gdrive_authenticated = False
            self.gdrive_service = None
            credential_store.delete_credential("gdrive_token")
            logger.info("Google Drive disconnected")
            self._on_log("Google Drive 연결 해제됨")

        elif service == "Dropbox":
            self.dropbox_authenticated = False
            self.dropbox_client = None
            credential_store.delete_credential("dropbox_token")
            logger.info("Dropbox disconnected")
            self._on_log("Dropbox 연결 해제됨")
