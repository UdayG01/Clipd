"""Create the hook artwork using Pillow from the separate renderer environment."""

from pathlib import Path
import sys
import unicodedata

from PIL import Image, ImageDraw, ImageFont


def characters(text):
    """Keep emoji sequences together, including variation selectors and joiners."""
    clusters = []
    for char in text:
        code = ord(char)
        if clusters and (unicodedata.combining(char) or code in (0xFE0F, 0x200D)
                         or 0x1F3FB <= code <= 0x1F3FF or clusters[-1].endswith('\u200d')):
            clusters[-1] += char
        else:
            clusters.append(char)
    return clusters


def wrap_hook(text, measure, limit):
    """Wrap words to the available width, splitting only oversized words."""
    lines = []
    for paragraph in text.split('\n'):
        line = ''
        for word in paragraph.split():
            candidate = f'{line} {word}' if line else word
            if measure(candidate) <= limit:
                line = candidate
                continue
            if line:
                lines.append(line)
                line = ''
            for cluster in characters(word):
                if line and measure(line + cluster) > limit:
                    lines.append(line)
                    line = ''
                line += cluster
        if line:
            lines.append(line)
    return lines


def make_card(text, output):
    image = Image.new('RGBA', (1080, 1920))
    draw = ImageDraw.Draw(image)

    def is_emoji(cluster):
        code = ord(cluster[0])
        return code >= 0x1F000 or 0x2600 <= code <= 0x27BF

    for size in range(76, 13, -2):
        font = ImageFont.truetype('C:/Windows/Fonts/impact.ttf', size)
        emoji = ImageFont.truetype('C:/Windows/Fonts/seguiemj.ttf', size)
        def measure(value):
            return sum(draw.textlength(c, font=emoji if is_emoji(c) else font) for c in characters(value))
        lines = wrap_hook(text.upper(), measure, 850)
        if len(lines) <= 2:
            break
    line_height = int(size * 1.25)
    max_width = max((measure(line) for line in lines), default=0)
    left = int((1080 - max_width) / 2 - 25)
    right = int((1080 + max_width) / 2 + 25)
    top = 270
    draw.rounded_rectangle((left, top, right, top + len(lines) * line_height + 28), radius=7, fill='white')
    for index, line in enumerate(lines):
        x = (1080 - measure(line)) / 2
        y = top + 14 + size + index * line_height
        for cluster in characters(line):
            color = is_emoji(cluster)
            draw.text((x, y), cluster, font=emoji if color else font, fill='black',
                      anchor='ls', embedded_color=color)
            x += measure(cluster)
    image.save(output)


if __name__ == '__main__':
    make_card(Path(sys.argv[1]).read_text(encoding='utf-8'), Path(sys.argv[2]))
