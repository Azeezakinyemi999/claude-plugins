# Folders to post from

One folder for each social page, in it one for each topic, and in that one
for each post. A post's folder has everything it needs, so the user opens it,
uploads what is there and pastes the text. You prepare; they post.

```text
Social media/
  START HERE.txt                      the lessons in their order, the other videos, and what to do once
  Instagram/
    Lesson 05 - How to ask for a deadline extension/
      0 - Read this first.txt         the steps for each post
      1 - Reel - Asking isn't enough/           the clip, Cover.jpg, Text to paste.txt
      2 - Swipe post - Two dates to write down/ Slide 1.jpg …, Alt texts.txt, Text to paste.txt
  LinkedIn page/ …
  YouTube/
    0 - All videos and links.txt
    Lesson 05 - How to ask for a deadline extension/
      0 - Read this first.txt         is it on YouTube already, and what is left to do
      the full video, Thumbnail.jpg, Captions.srt, and one file for each text
```

**When.** `[visibility.social.pages]` in `gradvault.toml` names the pages.
When it names one or more, these folders belong to the automatic step: make
them for every wide video, right after its pack. When it is empty, make none.
Older videos get them when the user asks.

- [Steps](#steps)
- [The plan](#the-plan)
- [Clips](#clips)
- [Slides to swipe](#slides-to-swipe)
- [The question](#the-question)
- [Which page gets what](#which-page-gets-what)
- [YouTube](#youtube)
- [The label for AI content](#the-label-for-ai-content)
- [What to look for](#what-to-look-for)
- [Changing something later](#changing-something-later)

## Steps

`<item>` is an id from `gv.py social list`.

1. `gv.py social new "<item>"` writes the plan,
   `visibility/social/<item>.json`, with everything that is already known.
2. `gv.py social scenes "<item>"` prints what is said and shown when, and
   draws a page of moments with a ruler along the edges. From it you read
   times and views.
3. Write the plan. Each `TODO` is an error until it is written.
4. `gv.py social check "<item>"`. Fix every ERROR; follow a WARN or say why
   not.
5. `gv.py social build "<item>" --pictures` draws only the pictures. Open
   `look.jpg`, which it names, and correct the plan until they are good.
6. `gv.py social build "<item>"` cuts the clips and fills the folders. That
   takes minutes and most of the processor: run it in the background, and
   never two at once.
7. Look at each clip in `reports/social/<item>/clip 1.jpg` and so on.

## The plan

| Field | What goes in |
|---|---|
| `name` | the topic. It becomes the folder's name on every page |
| `link`, `public` | the address of the full video, and whether everybody can watch it already. `{link}` in a text becomes it |
| `wait` | why none of this may be posted yet, in one sentence. The folder's name then ends with "(post later)", and START HERE.txt lists it apart |
| `order`, `goes_with` | its place in START HERE.txt; and, for an extra video, the item it follows best |
| `style` | `dark` or `light`: which colour is outside |
| `person` | the presenter on the covers, as in [a pack's picture](pack.md#the-picture) |
| `presenter` | the presenter's own clip and the part of the wide video it covers. `new` fills it in when the video was built here |
| `clips` | two or three parts of the video, upright |
| `swipe` | the slides |
| `question` | one question for polls, quizzes and stories |
| `pages` | for each page a list of posts |
| `thumbnail` | only when no thumbnail lies beside the video: a picture, or words and an object to draw one |
| `numbers` | figures that nobody says but that are right, such as a count you made. Each one is a claim you answer for |

Every file a plan names has to be there. Its path begins at the workspace.

## Clips

One idea in 15 to 45 seconds that needs nothing from before. It begins with
the problem or the surprise and ends with a whole sentence. The check
compares the times with the captions.

```json
{"from": "0:20.3", "to": "0:48.9", "title": "Asking isn't enough",
 "words": ["Asking", "*isn't enough*"],
 "shots": [{"to": "0:26.1", "big": true},
           {"to": "0:39", "view": [90, 250, 1240, 930]},
           {"card": {"eyebrow": "Before the deadline", "title": "Two dates", "lines": ["The day you asked", "The day they said yes"]}}],
 "cover": {"object": {"list": [["check", "Granted"], ["cross", "Only asked"]]}}}
```

`words` stand above the clip from its first picture to its last. Two to six
of them, as large as they get. They are what makes somebody stop.

Each part of `shots` shows one thing:

| | What is seen | Good for |
|---|---|---|
| `big` | the presenter alone, large | the first sentences |
| `view` | a part of the wide picture: left, top, right, bottom in its own pixels | a drawing, a screen |
| `card` | a card drawn again with large letters: a scene's id, or `eyebrow`, `title`, `lines` | lists and steps that would be too small |

- The presenter's window appears by itself below a view or a card, as long
  as their own clip covers the **whole** shot. So end a shot where they leave
  the picture.
- Choose a view that cuts through no word, and as narrow as it can be. In a
  window of 1000 pixels, a part 500 pixels wide is twice as large.
- The wide video zooms and fades. `"hold": 0.6` begins the shot with the
  picture 0.6 seconds later, when the movement is over (two seconds at most).
  A shorter one can freeze a trace of the scene before, so look at the first
  picture of the clip.
  `"stay": "0:47.8"` keeps the picture of that moment to the end of the shot:
  the next scene often fades in up to 0.4 seconds before its time. After the
  last word the picture always stays.
- A screen with invented data gets `"label": "Example data"`.
- The captions come from the video. A file stays under 16 MB, so WhatsApp
  takes it.

## Slides to swipe

The first slide makes the promise, each one after it holds one idea, and the
last one asks something. Six to nine in all. Somebody who only reads them has
learned the thing.

```json
{"title": "Two dates to write down before you ask for more time",
 "words": ["Two dates", "*to write down*"], "line": "Before you ask for more time",
 "object": {"rows": [["check", "You asked"], ["question", "They said yes"]]},
 "slides": [
   {"head": "Why two?", "text": "The first one is yours. Only the second one counts."},
   {"step": true, "head": "Ask early", "object": {"letter": ["Dear Professor *Example*,", "May I send my draft on [day]?"]}},
   {"step": true, "head": "Wait for the yes", "object": {"compare": {"no": "I've asked.", "yes": "They agreed on Tuesday."}}}],
 "end": {"words": ["Which one", "*do you have?*"], "ask": "Have you ever asked too late?"}}
```

`step` gives a slide the next number. Where the full video is stands on the
last slide by itself. One `object` a slide:

| `object` | Draws |
|---|---|
| `{"rows": [["check", "Granted", "3 May"], …]}` | up to seven lines. The mark is `check`, `cross`, `box`, `question`, `dot`, `none`, or one or two letters or figures. `1`, `2`, `3` are steps; any other figure says how many, so the item has to say it |
| `{"compare": {"no": "…", "yes": "…"}}` | not like this, like this; own labels with `no_label` and `yes_label` |
| `{"letter": ["…", "…"]}` | what somebody writes, by paragraph |
| `{"search": "…"}` | a search box |
| `{"struck": ["…"]}` | crossed-out words |
| `{"big": "14 days", "under": "…"}` | one figure or two short words, very large |
| `{"table": [["", "A", "B"], …]}` | up to seven rows and four columns |
| `{"still": 66, "box": […], "shows": "…"}` | a part of the video at that second; `shows` is for the alt text |
| `{"picture": "path", "shows": "…"}` | a picture in the workspace |

In every text `*stars*` highlight words and `[brackets]` mark what the reader
fills in. Too many words are an error, never small letters. The presenter is
on no slide, so these pictures need no label for AI content.

For `still`, take the narrowest box that still makes sense. Its text is only
readable when the box is not much wider than the slide.

## The question

`text`, and up to four `answers`. With `right` (the number of the right
answer) and `why` it is a quiz. Ask about something people know about
themselves, or let them try what the lesson teaches. Never ask for a name, a
grade or an address.

WhatsApp gets it as a poll with a message for the next day, Instagram as a
story with room for the sticker.

## Which page gets what

`pages` holds, for each page, posts of `use`, `title` (the folder's name) and
`text`, or `thread` for several posts that answer each other (X, Threads).

| Page | `use` |
|---|---|
| LinkedIn | `swipe` (becomes a PDF), `video`, `clip 1`, `slide 3`, `thumbnail`, `text` |
| Instagram | `clip 1` (a reel with its cover), `swipe`, `slide 3`, `story` |
| TikTok | `clip 1`, `swipe` (taller pictures) |
| Threads | `text`, `clip 1`, `slide 3`, `swipe`, `thumbnail` |
| X | `text`, `clip 1`, `slide 3`, `thumbnail` |
| WhatsApp | `thumbnail` (the new video with its link), `clip 1`, `poll`, `slide 3`, `text` |
| Facebook | as LinkedIn; the slides as pictures |
| YouTube community | `poll`, `slide 3`, `thumbnail`, `text` |

- **A lesson** has enough for three clips and three or four posts on each
  page. A short video about one task has two clips and two or three posts.
- Every post is written for its page ([other-networks.md](other-networks.md))
  and takes another part of the lesson. The same words twice are an error.
- The text of a clip or the video says that the presenter is an AI avatar.
  When only the voice can be heard, it says that about the voice.
- Links work on some pages only. On Instagram and TikTok say where the link
  is: in the bio.

## YouTube

`youtube` in `[visibility.social.pages]` gives every full video a folder, so
the user has everything in one place. The plan has no posts for it. The
folder comes from the finished video and its visibility pack: build the pack
first.

- One file for each field in YouTube Studio: `Title.txt`, `Other titles.txt`,
  `Description.txt`, `Tags.txt`, `Comment to pin.txt`, `Settings.txt`.
- Keep `link` and `public` in the plan true. `0 - Read this first.txt` and
  START HERE.txt take from them whether the video is on YouTube already.
  A wrong one makes the user upload it twice.
- After another title or picture in the pack, `gv.py social list` says
  `changed`: build again.

## The label for AI content

The pages want viewers to know. `0 - Read this first.txt` says it for each
clip, and START HERE.txt says it once for the account. The rules and their
sources are in [accounts.md](accounts.md#ai-content).

## What to look for

In `look.jpg`, and in one slide at full size:

- Can every word be read on a phone? Is a word cut at the edge of a still?
- Does the first slide say what is in it for the reader?
- Do covers hide the presenter's face, or the drawing behind it?

In every `clip N.jpg`:

- Does the first picture make sense without sound?
- Is each view complete, and does the presenter's window come and go at the
  right moments?
- Does the last picture still belong to the last sentence?

In the texts: read each one as somebody who sees only this post. Compare
every claim, number and name with the captions. The check knows only the
numbers.

## Changing something later

Change the plan, never a file in the folders, and build again: clips that
stay the same are not cut again, and files that are no longer needed go away.
A file the user changed is never replaced; the build stops and names it.
`--force` replaces it and keeps a copy; use it only with the user's yes.

When the user says the full video is public, set `public` to `true` and build
again: the reminder goes away. When the reason in `wait` is gone, empty it.
