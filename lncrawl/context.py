from functools import cached_property
import logging
from pathlib import Path
from typing import Optional, Union

logger = logging.getLogger(__name__)


class __AppContext__:
    @cached_property
    def config(self):
        from .config import Config

        return Config()

    @cached_property
    def activity(self):
        from .services.activity import UserActivityService

        return UserActivityService()

    @cached_property
    def admin(self):
        from .services.admin import AdminService

        return AdminService()

    @cached_property
    def github(self):
        from .services.github import GitHubService

        return GitHubService()

    @cached_property
    def health(self):
        from .services.health import SourceHealth

        return SourceHealth()

    @cached_property
    def logger(self):
        from .services.logger import Logger

        return Logger()

    @cached_property
    def db(self):
        from .services.db import DB

        return DB()

    @cached_property
    def mail(self):
        from .services.mail import MailService

        return MailService()

    @cached_property
    def http(self):
        from .services.fetch import FetchService

        return FetchService()

    @cached_property
    def files(self):
        from .services.file import FileService

        return FileService()

    @cached_property
    def scraper(self):
        from .services.scraper import ScraperService

        return ScraperService()

    @cached_property
    def sources(self):
        from .services.sources import Sources

        return Sources()

    @cached_property
    def users(self):
        from .services.users import UserService

        return UserService()

    @cached_property
    def novels(self):
        from .services.novels import NovelService

        return NovelService()

    @cached_property
    def recommendations(self):
        from .services.recommendations import RecommendationService

        return RecommendationService()

    @cached_property
    def tags(self):
        from .services.tags import TagService

        return TagService()

    @cached_property
    def secrets(self):
        from .services.secrets import SecretService

        return SecretService()

    @cached_property
    def volumes(self):
        from .services.volumes import VolumeService

        return VolumeService()

    @cached_property
    def chapters(self):
        from .services.chapters import ChapterService

        return ChapterService()

    @cached_property
    def artifacts(self):
        from .services.artifacts import ArtifactService

        return ArtifactService()

    @cached_property
    def exports(self):
        from .services.exporter import ExportService

        return ExportService()

    @cached_property
    def jobs(self):
        from .services.jobs.service import JobService

        return JobService()

    @cached_property
    def history(self):
        from .services.history import ReadHistoryService

        return ReadHistoryService()

    @cached_property
    def libraries(self):
        from .services.libraries import LibraryService

        return LibraryService()

    @cached_property
    def translator(self):
        from .services.translators import TranslationService

        return TranslationService()

    @cached_property
    def llm(self):
        from .services.llm import LLMService

        return LLMService()

    @cached_property
    def summarizer(self):
        from .services.summarizer import SummarizerService

        return SummarizerService()

    @cached_property
    def narrator(self):
        from .services.narration import NarrationService

        return NarrationService()

    @cached_property
    def coverage(self):
        from .services.coverage import CoverageService

        return CoverageService()

    @cached_property
    def crawler(self):
        from .services.crawler import CrawlerService

        return CrawlerService()

    @cached_property
    def binder(self):
        from .services.binder import BinderService

        return BinderService()

    @cached_property
    def tier(self):
        from .services.access import AccessManager

        return AccessManager()

    @cached_property
    def scheduler(self):
        from .services.scheduler import JobScheduler

        return JobScheduler()

    @cached_property
    def job_notifier(self):
        from .services.notifications import JobNotificationService

        return JobNotificationService()

    # ------------------------------------------------------------
    # Context management
    # ------------------------------------------------------------

    def __init__(self) -> None:
        self.__ready = False
        self.__config_file: Optional[Path] = None

    def destroy(self):
        self.__ready = False
        if "scheduler" in self.__dict__:
            self.scheduler.stop()
        if "sources" in self.__dict__:
            self.sources.close()
        if "mail" in self.__dict__:
            self.mail.close()
        if "db" in self.__dict__:
            self.db.close()
        if "translator" in self.__dict__:
            self.translator.close()
        if "llm" in self.__dict__:
            self.llm.close()
        if "narrator" in self.__dict__:
            self.narrator.close()
        if "scraper" in self.__dict__:
            self.scraper.close()

    def setup(
        self,
        log_level: Union[int, str, None] = None,
        config_file: Optional[Path] = None,
        reset_db_on_failure: bool = False,
        # This build ships a fixed, curated source set. Never replace it with
        # the full upstream index, which would re-download every crawler.
        sync_remote_index=False,
    ):
        if self.__ready:
            return

        # A soft restart must keep using the config file the process started with when
        # no explicit file is passed again. Falling back to the built-in default would
        # silently replace a custom deployment config.
        if config_file is None:
            config_file = self.__config_file

        try:
            self.logger.setup(log_level)
            self.config.load(config_file)
            self.db.bootstrap(reset_db_on_failure)
            self.users.setup_admin()
            self.secrets.setup_secret()
            self.sources.load(sync_remote_index)
        except Exception:
            # A failed bootstrap must not leave the context looking ready: the next
            # setup call would otherwise return without retrying.
            self.__ready = False
            raise

        self.__config_file = self.config.config_file
        self.__ready = True


ctx = __AppContext__()
