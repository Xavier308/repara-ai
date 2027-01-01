"""Diseño y textos de los emails.

Los clientes de correo solo entienden HTML viejo: tablas, estilos en cada etiqueta y nada de SVG.
Muchos bloquean las imágenes, así que el email tiene que entenderse sin ellas.
"""

from html import escape
from typing import Literal, NamedTuple

Language = Literal["es", "en"]

FONT = "font-family:Barlow,'Segoe UI',Helvetica,Arial,sans-serif;"
INK, MUTED, FLOOR, LINE, LIME = "#061025", "#4d5a68", "#e4e9e8", "#bcc7c6", "#d6ff2c"
PORTFOLIO = "https://www.xavierjcruz.dev"


class Content(NamedTuple):
    subject: str
    text: str
    html: str


CODE = {
    "es": {
        "subject": "{code} es tu código de Repara AI",
        "intro": "Escribe este código en Repara AI para confirmar tu email:",
        "note": "Vence en {minutes} minutos. Si no lo pediste, ignora este mensaje.",
    },
    "en": {
        "subject": "{code} is your Repara AI code",
        "intro": "Enter this code in Repara AI to confirm your email:",
        "note": "It expires in {minutes} minutes. If you didn't ask for it, ignore this message.",
    },
}

WELCOME = {
    "es": {
        "subject": "Tu cuenta de Repara AI está lista",
        "title": "¡Felicidades, tu cuenta está lista!",
        "intro": "Ya tienes un sitio para tus máquinas, sus manuales y lo que aprendes "
        "cada vez que arreglas una.",
        "start": "Para empezar:",
        "steps": [
            ("Mira un ejemplo", "Hay ocho máquinas con fallas conocidas y su manual."),
            ("Personalízalo", "Se añade a tus máquinas y lo adaptas a tu taller."),
            ("Anota tus reparaciones", "Guarda cada falla con los pasos que la resolvieron."),
        ],
        "button": "Abrir Repara AI",
        "why": "Recibes este email porque se creó una cuenta con {email}.",
        "author": "Repara AI es un proyecto de portafolio de Xavier J. Cruz",
    },
    "en": {
        "subject": "Your Repara AI account is ready",
        "title": "Congratulations, your account is ready!",
        "intro": "You now have one place for your machines, their manuals and what you learn "
        "every time you fix one.",
        "start": "To get started:",
        "steps": [
            ("Look at an example", "There are eight machines with known issues and their manual."),
            ("Customize it", "It’s added to your machines and you adapt it to your shop."),
            ("Write down your repairs", "Save each issue with the steps that solved it."),
        ],
        "button": "Open Repara AI",
        "why": "You’re getting this email because an account was created with {email}.",
        "author": "Repara AI is a portfolio project by Xavier J. Cruz",
    },
}


MANUAL = {
    "es": {
        "ready": {
            "subject": "Tu manual está listo: {machine}",
            "title": "Tu manual está listo",
            "intro": "Terminamos de leer “{filename}”. Ya puedes preguntarle al asistente sobre "
            "{machine}, y te dirá en qué página está cada respuesta.",
        },
        "failed": {
            "subject": "No pudimos leer tu manual: {machine}",
            "title": "No pudimos leer tu manual",
            "intro": "Algo falló al leer “{filename}”, de {machine}. Bórralo de la máquina y "
            "súbelo otra vez.",
        },
        "wrong": {
            "subject": "Revisa el manual de {machine}",
            "title": "¿Es el manual correcto?",
            "intro": "“{filename}” parece ser el manual de {about}, no de {machine}. El asistente "
            "no lo usará hasta que lo cambies o confirmes que es el correcto.",
        },
        "button": "Abrir la máquina",
        "why": "Recibes este email porque subiste un manual que tardaba en procesarse.",
    },
    "en": {
        "ready": {
            "subject": "Your manual is ready: {machine}",
            "title": "Your manual is ready",
            "intro": "We’ve finished reading “{filename}”. You can now ask the assistant about "
            "{machine}, and it will tell you which page each answer is on.",
        },
        "failed": {
            "subject": "We couldn’t read your manual: {machine}",
            "title": "We couldn’t read your manual",
            "intro": "Something went wrong while reading “{filename}”, for {machine}. Delete it "
            "from the machine and upload it again.",
        },
        "wrong": {
            "subject": "Check the manual for {machine}",
            "title": "Is this the right manual?",
            "intro": "“{filename}” looks like the manual for {about}, not for {machine}. The "
            "assistant won’t use it until you replace it or confirm it’s the right one.",
        },
        "button": "Open the machine",
        "why": "You’re getting this email because you uploaded a manual that took a while.",
    },
}


INVITATION = {
    "es": {
        "subject": "{inviter} te invitó al equipo {org}",
        "title": "Te invitaron a un equipo",
        "intro": "{inviter} quiere que entres a “{org}” en Repara AI como {role}. Allí están las "
        "máquinas del equipo, con sus manuales y las fallas que ya saben resolver.",
        "how": "Entra o crea tu cuenta con {address} y acepta la invitación en Equipos.",
        "roles": {"admin": "admin", "technician": "técnico", "learner": "aprendiz"},
        "button": "Ver la invitación",
        "why": "Si no conoces a esta persona, ignora este mensaje: no pasa nada hasta que aceptes.",
    },
    "en": {
        "subject": "{inviter} invited you to the {org} team",
        "title": "You’ve been invited to a team",
        "intro": "{inviter} wants you to join “{org}” on Repara AI as {role}. That’s where the "
        "team keeps its machines, with their manuals and the issues they know how to fix.",
        "how": "Log in or create your account with {address} and accept the invitation in Teams.",
        "roles": {"admin": "an admin", "technician": "a technician", "learner": "a learner"},
        "button": "See the invitation",
        "why": "If you don’t know this person, ignore this message: nothing happens until you "
        "accept.",
    },
}


def _page(language: Language, preview: str, header: str, body: str, footer: str) -> str:
    return f"""<!doctype html>
<html lang="{language}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
</head>
<body style="margin:0;padding:0;background:{FLOOR};">
<div style="display:none;max-height:0;overflow:hidden;">{preview}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" bgcolor="{FLOOR}">
<tr><td align="center" style="padding:24px 12px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px;">
<tr><td bgcolor="{INK}" style="border-radius:10px 10px 0 0;{FONT}color:#ffffff;">{header}</td></tr>
<tr><td bgcolor="#ffffff" style="padding:32px 28px;border-radius:0 0 10px 10px;{FONT}\
font-size:17px;line-height:1.5;color:{INK};">{body}</td></tr>
<tr><td style="padding:20px 28px;{FONT}font-size:14px;line-height:1.5;color:{MUTED};">\
{footer}</td></tr>
</table>
</td></tr>
</table>
</body>
</html>"""


def _button(link: str, label: str) -> str:
    return (
        f'<table role="presentation" cellpadding="0" cellspacing="0" style="margin-top:10px;">'
        f'<tr><td bgcolor="{LIME}" style="border:2px solid {INK};border-radius:6px;">'
        f'<a href="{link}" style="display:inline-block;padding:13px 24px;{FONT}font-size:17px;'
        f'font-weight:700;color:{INK};text-decoration:none;">{label}</a></td></tr></table>'
    )


def code(value: str, minutes: int, language: Language) -> Content:
    t = CODE[language]
    note = t["note"].format(minutes=minutes)
    body = (
        f'<p style="margin:0 0 16px;">{t["intro"]}</p>'
        f'<p style="margin:0;padding:16px;background:{FLOOR};border:1px solid {LINE};'
        f"border-radius:6px;text-align:center;font-size:34px;line-height:1.2;font-weight:700;"
        f'letter-spacing:6px;">{value}</p>'
    )
    header = '<p style="margin:0;padding:18px 28px;font-size:22px;font-weight:700;">Repara AI</p>'
    return Content(
        subject=t["subject"].format(code=value),
        text=f"{t['intro']}\n\n{value}\n\n{note}\n",
        html=_page(language, note, header, body, note),
    )


def welcome(email: str, url: str, language: Language) -> Content:
    t = WELCOME[language]
    link = f"{url}/ejemplos"
    why = t["why"].format(email=email)
    header = (
        f'<img src="{url}/email/bienvenida.jpg" width="600" alt="Repara AI" '
        'style="display:block;width:100%;height:auto;border:0;border-radius:10px 10px 0 0;'
        'font-size:24px;line-height:3;font-weight:700;text-align:center;color:#ffffff;">'
    )
    steps = "".join(
        f'<tr><td valign="top" style="padding:0 14px 16px 0;">'
        f'<div style="width:30px;height:30px;border-radius:5px;background:{INK};color:{LIME};'
        f'font-size:17px;line-height:30px;font-weight:700;text-align:center;">{number}</div></td>'
        f'<td valign="top" style="padding:0 0 16px;{FONT}font-size:17px;line-height:1.45;'
        f'color:{INK};"><strong>{title}</strong><br>'
        f'<span style="color:{MUTED};">{detail}</span></td></tr>'
        for number, (title, detail) in enumerate(t["steps"], 1)
    )
    body = (
        f'<h1 style="margin:0 0 12px;font-size:28px;line-height:1.2;">{t["title"]}</h1>'
        f'<p style="margin:0 0 24px;">{t["intro"]}</p>'
        f'<p style="margin:0 0 14px;font-weight:700;">{t["start"]}</p>'
        f'<table role="presentation" cellpadding="0" cellspacing="0">{steps}</table>'
        + _button(link, t["button"])
    )
    footer = (
        f'<p style="margin:0 0 6px;">{escape(why)}</p>'
        f'<p style="margin:0;"><a href="{PORTFOLIO}" style="color:{MUTED};">{t["author"]}</a></p>'
    )
    steps_text = "\n".join(f"{n}. {a}: {b}" for n, (a, b) in enumerate(t["steps"], 1))
    return Content(
        subject=t["subject"],
        text=f"{t['title']}\n\n{t['intro']}\n\n{t['start']}\n{steps_text}\n\n"
        f"{t['button']}: {link}\n\n{why}\n{t['author']}: {PORTFOLIO}\n",
        html=_page(language, t["intro"], header, body, footer),
    )


def manual(
    *, state: str, filename: str, machine: str, link: str, language: Language, about: str = ""
) -> Content:
    """`state`: ready, failed o wrong (parece de otra máquina, `about`)."""
    t = MANUAL[language]
    texts = t[state]
    intro = texts["intro"].format(filename=filename, machine=machine, about=about)
    safe = escape(intro)
    header = '<p style="margin:0;padding:18px 28px;font-size:22px;font-weight:700;">Repara AI</p>'
    body = (
        f'<h1 style="margin:0 0 12px;font-size:26px;line-height:1.2;">{texts["title"]}</h1>'
        f'<p style="margin:0 0 18px;">{safe}</p>' + _button(link, t["button"])
    )
    subject = " ".join(texts["subject"].format(machine=machine).split())
    return Content(
        subject=subject,
        text=f"{texts['title']}\n\n{intro}\n\n{t['button']}: {link}\n\n{t['why']}\n",
        html=_page(language, safe, header, body, t["why"]),
    )


def invitation(
    *, org: str, inviter: str, address: str, role: str, link: str, language: Language
) -> Content:
    t = INVITATION[language]
    intro = t["intro"].format(inviter=inviter, org=org, role=t["roles"][role])
    how = t["how"].format(address=address)
    header = '<p style="margin:0;padding:18px 28px;font-size:22px;font-weight:700;">Repara AI</p>'
    body = (
        f'<h1 style="margin:0 0 12px;font-size:26px;line-height:1.2;">{t["title"]}</h1>'
        f'<p style="margin:0 0 14px;">{escape(intro)}</p>'
        f'<p style="margin:0 0 18px;">{escape(how)}</p>' + _button(link, t["button"])
    )
    return Content(
        subject=" ".join(t["subject"].format(inviter=inviter, org=org).split()),
        text=f"{t['title']}\n\n{intro}\n\n{how}\n\n{t['button']}: {link}\n\n{t['why']}\n",
        html=_page(language, escape(intro), header, body, t["why"]),
    )
