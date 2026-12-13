# --------------------------------------------------------------------------------------
# NOTE: This module is no longer in use.
# the source creation method needs to be refactored before it can be reactivated.
# --------------------------------------------------------------------------------------

from enum import Enum
import re
from typing import List, Optional

import questionary
from rich import print
from scraper import extract_base, extract_host, validate_url
import typer

from ...assets.languages import language_codes
from ...context import ctx
from .app import app


class Feature(str, Enum):
    has_manga = "manga"
    has_mtl = "mtl"
    can_search = "search"
    can_login = "login"
    has_volumes = "volumes"


@app.command("create", help="Create a source.")
def create_one(
    non_interactive: bool = typer.Option(
        False,
        "--noin",
        help="Disable interactive mode",
    ),
    locale: Optional[str] = typer.Option(
        None,
        "-l",
        "--locale",
        help="Content language (ISO 639-1 code)",
    ),
    features: Optional[List[Feature]] = typer.Option(
        None,
        "-f",
        "--features",
        help="Crawler features. e.g.: -f search -f mtl",
    ),
    overwrite: bool = typer.Option(
        False,
        "--overwrite",
        is_flag=True,
        help="Replace existing crawler with new one",
    ),
    url: str = typer.Argument(
        default=None,
        help="The URL of the source website.",
    ),
):
    # validate host
    host = extract_host(url)
    if not host:
        if non_interactive:
            print(f"[red]Invalid URL: {url}[/red]")
            return
        url = _prompt_url()
        host = extract_host(url)
        if not host:
            return

    # ensure locale
    if locale is None:
        locale = "" if non_interactive else _prompt_locale()

    # build crawler name and file_name
    name = " ".join(host.split(".")).title()
    name = re.sub(r"[^A-Za-z0-9]", "_", name)
    file_name = name.casefold()
    name = name.replace("_", "")
    name += "Crawler"

    # check file path
    file_path = _build_path(locale, file_name)
    if (
        file_path.is_file()
        and not overwrite
        and (non_interactive or not _prompt_replace(str(file_path)))
    ):
        print(f"[red]A file already exists for [b]{host}[/b]:[/red] [cyan]{file_path}[/cyan]")
        return

    # ensure capabilities
    if features is None:
        if non_interactive:
            features = []
        else:
            features = _prompt_features()

    # generate content stub
    base_url = extract_base(url)
    content = _generate_stub(
        name=name,
        base_url=base_url,
        features=features,
    )

    # save content
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text(content, encoding="utf-8")
    print(f"[green]Created crawler for [b]{host}[/b]:[/green] [cyan]{file_path}[/cyan]")


def _build_path(locale: str, file_name: str):
    file_path = ctx.config.crawler.local_sources
    file_path /= locale or "multi"
    if locale == "en":
        file_path /= file_name[0]
    file_path /= file_name + ".py"
    return file_path


def _prompt_url() -> str:
    print("[i]The URL must start with [cyan]http[/cyan] or [cyan]https[/cyan].[/i]")
    return questionary.text(
        "Website URL:",
        qmark="🌐",
        validate=validate_url,
    ).ask()


def _prompt_locale() -> str:
    choices = [f"[{c:02}] {n}" for c, n in sorted(language_codes.items())]

    print("[i]Leave empty if locale is unknown or content is in multiple language:[/i]")
    language = questionary.autocomplete(
        "Enter language (ISO 639-1 code)",
        choices=choices,
        validate=lambda s: (s in choices) or (s in language_codes),
    ).ask()

    if len(language) > 2:
        language = language[1:3].strip()
    return language


def _prompt_features() -> List[Feature]:
    selected = questionary.checkbox(
        "Enable features:",
        choices=list(Feature),
    ).ask()
    return [Feature(v) for v in selected]


def _prompt_replace(file: str) -> bool:
    print(f"[i][cyan]{file}[/cyan][/i]")
    return questionary.confirm(
        "Crawler file already exists. Do you want to replace it?",
        default=False,
    ).ask()


def _generate_stub(name: str, base_url: str, features: List[Feature]):
    content = """# -*- coding: utf-8 -*-
import logging
from typing import Iterable, Optional

from lncrawl.core import Chapter, Novel, PageSoup, SoupTemplate Volume

logger = logging.getLogger(__name__)

"""

    content += f"""
class {name}(SoupTemplate):
    \"\"\"Declarative selectors over the shared scraper session.\"\"\"

    base_url = ["{base_url}"]
    has_manga = {Feature.has_manga in features}
    has_mtl = {Feature.has_mtl in features}
    can_login = {Feature.can_login in features}
    can_search = {Feature.can_search in features}

    # Enforced per source domain across all concurrent jobs.
    # request_rate_limit = 3.0  # max requests per second
"""

    if Feature.can_search in features:
        content += """
    search_item_list_selector = ""
    search_item_title_selector = ""
    search_item_url_selector = ""
    search_item_info_selector = ""
"""

    content += """
    novel_title_selector = ""
    novel_author_selector = ""
    novel_tags_selector = ""
    novel_synopsis_selector = ""
"""

    if Feature.has_volumes in features:
        content += """
    volume_list_selector = ""
    volume_title_selector = ""
"""

    content += """
    chapter_list_selector = ""
    chapter_title_selector = ""
    chapter_url_selector = ""
    chapter_body_selector = ""
"""

    content += """
    def initialize(self) -> None:
        # You can customize `TextCleaner` and other necessary things.
        super().initialize()
"""

    if Feature.can_login in features:
        content += """
    def login(self, username_or_email: str, password_or_token: str) -> None:
        # Add logic to login when can_login is used.
        pass
"""

    if Feature.can_search in features:
        content += """
    def build_search_url(self, query: str) -> str:
        # URL of the search results page for the given query.
        # Example:
        # return f"{self.scraper.origin}search?q={query}"
        raise NotImplementedError()

    # Optional: set search_item_*_selector on the class, or override select_search_item_list().
"""

    if Feature.has_volumes in features:
        content += """
    def select_volume_tags(self, soup: PageSoup, novel: Novel) -> Iterable[PageSoup]:
        # Example: return soup.select("#toc .vol-item")
        return super().select_volume_tags(soup, novel)
"""

    content += """
    def select_chapter_tags(
        self,
        soup: PageSoup,
        novel: Novel,
        volume: Optional[Volume] = None,
    ) -> Iterable[PageSoup]:
        # When volume is set, soup is usually the volume block; otherwise the novel page.
        # Example: return soup.select("ul.chapter-list li a")
        return super().select_chapter_tags(soup, novel, volume)
"""

    return content
