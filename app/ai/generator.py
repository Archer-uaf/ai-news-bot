from app.ai.openai_client import get_openai_client
from app.config import settings

def generate_post_text(news):
    client = get_openai_client()

    source_text = "\n".join(
        [
            f"Title: {news.title or ''}",
            f"Summary: {news.summary or ''}",
            f"Raw text: {news.raw_text or ''}",
            f"Source: {news.source or ''}",
        ]
    )

    prompt = (
        "Зроби короткий, але змістовний і цікавий опис новини для новинного Telegram-каналу. "
        "Специфіка каналу - новини про Київ; Цільова Аудиторія - кияни і гості Києва. "
        "Додай emoji, зроби текст яскравим, лаконічним і зрозумілим. "
        "Наприкінці додай короткий call to action. "
        "Не вигадуй фактів, яких немає у вхідному тексті. "
        "Не додавай наприкінці поста слова 'Джерело' або 'Source', URL чи інші посилання. "
        "Текст має виглядати як авторський матеріал каналу."
    )

    response = client.chat.completions.create(
        model=settings.openai_model,
        messages=[
            {"role": "system", "content": prompt},
            {"role": "user", "content": source_text},
        ],
        max_tokens=512,
        temperature=0.7,
    )


    if not response.choices:
        raise RuntimeError("OpenAI returned no response choices.")

    content = response.choices[0].message.content
    if not content or not content.strip():
        raise RuntimeError("OpenAI returned an empty response.")

    return content.strip()
