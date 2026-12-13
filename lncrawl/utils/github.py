_GITHUB_REPO = "lncrawl/lightnovel-crawler"
_DEFAULT_BRANCH = "dev"


class GithubClient:
    @staticmethod
    def get_remote_view_link(file_path: str, branch: str = _DEFAULT_BRANCH):
        return f"https://github.com/{_GITHUB_REPO}/blob/{branch}/{file_path.strip('/')}"

    @staticmethod
    def get_remote_raw_link(file_path: str, branch: str = _DEFAULT_BRANCH) -> str:
        return f"https://raw.githubusercontent.com/{_GITHUB_REPO}/{branch}/{file_path.strip('/')}"
