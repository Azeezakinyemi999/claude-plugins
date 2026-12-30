# The pack, field by field

A pack is one JSON file, `visibility/<item>.json` in the workspace.
`gv.py visibility new` writes it with everything that is already known. Each
`TODO` is an error until you have written it. The texts and pictures are
made from this file, so it is the only place to change a word.

- [For every item](#for-every-item)
- [For a video](#for-a-video)
- [The picture](#the-picture)
- [For a picture or a set](#for-a-picture-or-a-set)
- [For documents](#for-documents)
- [Posts](#posts)
- [In another language](#in-another-language)
- [What the check can't see](#what-the-check-cant-see)

The examples below are about an invented lesson, "How to ask for a deadline
extension". The rule it teaches: a draft can arrive late only if the
extension was granted before the deadline.

## For every item

| Field | What goes in | Limits |
|---|---|---|
| `item`, `kind`, `language` | written by `new`; leave them | |
| `name` | the clear name. It becomes the name of the files: `Lesson 05 - How to ask for a deadline extension` | none of `\ / : * ? " < > \|`; no "final", "v3" or date |
| `search.phrase` | the words people type, exactly as they type them | two to nine words |
| `search.also` | other ways to ask the same thing; use them in tags, chapters and posts | |
| `search.checked` | where and when you looked: `YouTube suggestions, 2027-01-31`; or that you couldn't | |
| `promise` | one sentence: what somebody can do afterwards. Write it before the title | 15 to 220 characters |
| `posts` | one entry for each page in `visibility.networks` that suits the item | [below](#posts) |
| `link` | the public address, once there is one. `{link}` in a post becomes it | starts with `https://` |
| `open_points` | what only the creator can decide or give, one short sentence each. They stand first in the texts, so nobody overlooks them | |

**What the files are called.** The one wide video with a number, and the
documents of a lesson, give their files that number: `Lesson 05 -
thumbnail.jpg`. A lesson can have many pictures and Shorts, so theirs carry
the whole name: `Lesson 05 - One search is enough - alt text and posts.txt`.
So do two wide videos with the same number in one folder.

## For a video

Everything here is needed for a wide video. A Short needs no chapters, tags,
cards, clips or comment to pin. A video of less than a minute needs no
chapters (`[]`).

| Field | What goes in | Limits |
|---|---|---|
| `ai_presenter` | `true` when an AI avatar is seen, `false` when the creator was filmed | never guess: ask |
| `title` | the search words early, then what the viewer gets | 100 characters; a phone shows about 70 |
| `other_titles` | two more, each with another reason to click | |
| `description.first` | what the viewer gets, with the search words. It is all most people read | about 185 characters stand above "more" |
| `description.why` | the problem, in the creator's own words | |
| `description.learn` | three to five results, not a table of contents | two to six |
| `description.more` | something to copy, such as the search shown in the video | |
| `description.resources` | `{"text", "url"}`: the website, a guide, a source named in the video | https |
| `description.notes` | for example that the names on the screen are made up. They stand on their own, below the links | |
| `chapters` | `["0:16", "What counts as an extension"]`, where a sentence begins | first one at 0:00, three or more, 10 seconds or longer each, names up to 50 characters |
| `tags` | the search phrase first, exactly, then the other ways to type it | 5 to 15, together 500 characters |
| `hashtags` | about the topic. The brand's own one is added last | 5 with the brand's |
| `playlist` | a name from `[visibility.playlists]` | |
| `watch_next` | `name`, `title` and, once it is public, `url` of the video that follows logically. `null` when there is none | viewers see it only with an address: its own or the playlist's |
| `cards` | `{"at": "1:20", "to": "Lesson 6", "title": …}`, where another video helps | five |
| `pinned_comment` | a question people like to answer, about their own case | |
| `shorts` | `from`, `to`, `title`, `first_words`: parts that make sense alone | see below |

**Titles.** Weak: "My experience with deadlines". Good: "How to ask for a
deadline extension (before it's too late)". The two others say it from
another side: "Can you submit after the deadline? Only in this case".

**Chapters.** `new` puts them where a scene or a sentence begins. Move them
to where the topic changes, and name them as a viewer would ask: "What if
they don't answer?" instead of "Part 3".

**Clips (`shorts`).** One to three parts of 15 to 60 seconds. Each one
begins and ends with a whole sentence, teaches one thing and needs nothing
from before. Give the times to a tenth of a second (`"from": "0:20.3"`),
because a whole second often cuts into a word. The check compares them with
the captions and names the right ones. Look at the first frame of each clip:
where one scene fades into the next, it shows both. Then begin a little
later, if the first word leaves room. `first_words` stand large on that
frame, so they are the problem or the surprise: "Asking isn't enough". The
pack says where to cut. When the settings name pages for
[the folders to post from](social-folders.md), the clips are cut there;
otherwise that is the user's step.

**`why`** is worth the most care, because it sounds like a person. Take it
from what the creator says: "You send the request on the last day and think
you have more time. You don't, until somebody says yes."

## The picture

One set of words and one idea give every size: the thumbnail (1920 × 1080),
the upright picture for posts (1080 × 1350), the pin (1000 × 1500) and a
Short's cover (1080 × 1920).

| Field | What goes in |
|---|---|
| `words` | two to five words in one to three lines; `*stars*` mark the strongest ones: `["Asking", "*isn't enough*"]`. They add to the title and never repeat it |
| `style` | `dark` (the brand's colour) or `light` (the paper colour). Change between them, so a row of videos doesn't look like one video |
| `object` | one thing, chosen from the list below |
| `person` | `{"at": 12.4}`, the second in the presenter's clip; `false` for none |
| `alt` | what the picture shows, in one or two sentences, for people who can't see it. Not "image of". It stands above the posts in the text file, to paste with the picture |

| `object` | Draws | Good for |
|---|---|---|
| `{"search": "words"}` | a search box | finding something |
| `{"list": [["check", "Granted", "3 May"], ["cross", "Only asked"]]}` | up to four rows with `check`, `box`, `cross`, `mail`, `file`, `question` or `none` | comparing, a checklist, who has answered |
| `{"struck": ["Date of birth"]}` | up to three crossed-out lines | what to leave out |
| `{"note": ["Dear Professor,", "…"]}` | up to three lines of a letter | emails and letters |
| `{"stamp": "Too late"}` | a paper with a red stamp | a decision |
| `{"yes_no": true}` | a green tick and a red cross | two choices |
| `{"picture": "path"}` | a picture, or the first page of a PDF, Word file or deck in the workspace | a screen, a document |

`title` gives a list, struck, stamp or note a small heading.

`person` can also say `from` (another clip), `file` (a picture of the
presenter), `x`, `top` and `size` (where and how large), `light` (brighter
or darker) and `without` (corners of a part to leave out, such as a chair).
Use only the creator's own clips and photos. On a Mac with Apple's command
line tools the presenter is cut out; elsewhere they are shown in a frame.

A screen of an app or a document may show only example data or the creator's
own work, never somebody's real details.

## For a picture or a set

`alt` holds one text for each picture, in order. Say what it shows and what
it says, in one or two sentences: "Two dates on a line. The extension was
asked for before the deadline and granted after it, so the draft is late."
When the picture is mostly text, write the text itself.

The picture is posted as it is. Open it about 360 pixels wide, as on a
phone. If a word in it is wrong or can't be read, make it again first.

With the lesson's number at the beginning of its name, as `visibility.name`
has it (`Lesson 05 - Two dates.png`), `new` names the lesson, and the check
compares the numbers in your texts with it. In an alt text, write what is
only seen as a word ("four boxes"). Figures there count as claims.

## For documents

All files of a lesson share one pack. The files themselves stay as they are.

| Field | What goes in | Limits |
|---|---|---|
| `page.title` | what a search result shows: "Deadline extension guide and checklist" | 60 characters |
| `page.description` | what people get and what it helps them do | 50 to 160 characters |
| `page.address` | the end of the address: `ask-for-a-deadline-extension` | small letters and `-` |
| `documents` | for each `kind`: a `name` people understand, and `for`, when they need it | all kinds, each once |

Not "Worksheet v2", but "Practice sheet: write your request", and "for":
"When you've read the guide and want to try it on your own case."

A document never goes to YouTube. Its posts say which problem the file
solves, and lead to the page.

## Posts

`posts` has one entry for each page: a list of posts, or
`{"not_this_time": "<why>"}`.

| Field | What goes in |
|---|---|
| `text` | the whole post as it will be read, with its line breaks and hashtags. `{link}` stands for the address |
| `with` | what goes with it: `clip 1`, `the picture for posts`, `a poll with these four answers` |
| `title` | Pinterest and Reddit only |
| `where` | the board (Pinterest) or the community (Reddit) |
| `alt` | only for a picture that isn't the pack's own; what that one shows already stands above the posts |

Several posts for X are one thread. Anywhere else, several posts are for
different days. What each page needs is in
[other-networks.md](other-networks.md).

## In another language

Write everything in the item's language, also the search phrase, and look up
that phrase with `--language` and `--country`. `labels` holds the fixed
lines of the description ("In this video, you will learn:") in that
language, and in `labels.ai` the line about the AI presenter. The check
reminds you that a fluent reader has to read the texts. Say so in your
report, and never call them reviewed yourself.

## What the check can't see

The check finds missing parts, texts that are too long, times that don't
match the captions, private details, begging, the same post twice, numbers
nobody says in the item, and a file for the picture that isn't there. It
can't tell whether

- a claim, a name or a quote is right: compare it with the captions;
- the title promises more than the item gives;
- the words sound like the creator;
- somebody would want to click.

Those are yours.
