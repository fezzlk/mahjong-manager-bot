import env_var


def legal_links_text() -> str:
    """LINE だけで使う人が規約を開けるよう、ヘルプに添える案内。"""
    return (
        f"利用規約\n{env_var.SERVER_URL}terms\n\n"
        f"プライバシーポリシー\n{env_var.SERVER_URL}privacy"
    )
