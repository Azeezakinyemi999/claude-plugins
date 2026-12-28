# YouTube

What decides, in this order: **the topic** (does anybody look for it?), **the
title and the picture** (do strangers click?), **the first 30 seconds** (do
they stay?), and what they watch next. Descriptions, chapters and subtitles
help people and search. Tags and file names hardly matter. Spend the time in
that order.

- [Search words](#search-words)
- [Title](#title)
- [Thumbnail](#thumbnail)
- [Description](#description)
- [Chapters, tags and hashtags](#chapters-tags-and-hashtags)
- [Settings for each upload](#settings-for-each-upload)
- [What to watch next](#what-to-watch-next)
- [Shorts](#shorts)
- [The video's own beginning](#the-videos-own-beginning)
- [When it is public](#when-it-is-public)
- [What YouTube itself says](#what-youtube-itself-says)

## Search words

Best before the script is written, because then the presenter can say them in
the first sentence. For a finished video, choose the words it answers best.

`scripts/search_words.py` shows what YouTube suggests under a phrase. The
user can look in more places, signed in: the Trends tab of YouTube Studio,
Google Trends with "YouTube Search" chosen, "People also ask" on Google,
questions on Reddit, and the comments under videos on the same topic.

A small channel wins with a narrow question it answers completely:

| Too broad | Better |
|---|---|
| scholarships | how to find fully funded PhD positions in the USA |
| academic writing | how to write a research gap in a literature review |
| PhD applications | how to email a professor for PhD supervision |
| research tools | how to organize research papers using Zotero |
| graduate school | how to find graduate assistantships before applying |

## Title

- The search words are in it, naturally, and near the beginning.
- It says what the viewer gets. A stranger understands it.
- No word that can go, and nothing the video doesn't give.
- Write three, then choose. The other two are for a test later.

| Weak | Good |
|---|---|
| My experience with graduate school applications | How to find fully funded PhD programs in the USA |
| Everything about recommendation letters | How to ask for a recommendation letter (what to send with it) |

"How I found …" is allowed only when the creator says so in the video.

## Thumbnail

- One thing to look at first, strong contrast, no decoration.
- Two to five words, readable on a phone. YouTube writes the length over the
  lower right corner, so nothing important goes there.
- The words add something. They don't repeat the title:

| Title | Words on the picture |
|---|---|
| How to find fully funded PhD programs | WHO PAYS? |
| How to email a professor for PhD supervision | WHAT TO WRITE |
| How to write a research proposal | START HERE |
| Common mistakes in PhD applications | AVOID THESE |

- No extra logo. The channel's picture already stands beside it.
- The user can test up to three thumbnails or titles in YouTube Studio when
  the channel has that feature.

## Description

The pack puts it together in this order: what the viewer gets (`first`), the
problem (`why`), what they'll learn (`learn`), something to copy (`more`),
chapters, links (`resources`), notes (`notes`), what to watch next when there
is an address for it, the line about the AI presenter, hashtags.

The first two lines do the work: specific, useful, with the search words. A
list of keywords there is an error, and so is a greeting.

## Chapters, tags and hashtags

- **Chapters** follow what is really said. Each one starts where a sentence
  starts.
- **Tags:** the search phrase first, then the other ways to type it, common
  misspellings and the two spellings of the brand. Ten are plenty.
- **Hashtags:** two to four about the topic, then the brand's own. No
  #viral, #fyp or anything the video isn't about.

## Settings for each upload

The pack prints these under "IN YOUTUBE STUDIO, AFTER THE UPLOAD". The user
makes them by hand.

| Setting | Choose |
|---|---|
| Category, video language | as in the pack |
| Subtitles | upload the `.srt` file; correct the automatic ones otherwise |
| Playlist | as in the pack |
| Made for kids | what is true. For students and adults: No |
| Altered or synthetic content | Yes when an AI avatar is seen that looks like a real person. YouTube doesn't ask for it when only the creator's own cloned voice is heard |
| Paid promotion | only when somebody paid |
| Comments | on, with moderation |
| Embedding, notify subscribers | on |
| Automatic chapters | off when the description has its own |
| Remixing as a Short | on if the user is fine with others using parts |
| Age restriction | off, unless the content needs it |
| Licence | Standard YouTube licence |
| Visibility | private or unlisted until the user has looked at it; public when they decide |

## What to watch next

Every video leads to one other video that a viewer would want now.

- **End screen:** the last 5 to 20 seconds, with the next video or the
  playlist, and Subscribe. It works for videos of 25 seconds or more. Both
  videos have to be public first.
- **Playlist:** named after the problem it solves.
- **Cards:** at the moment the other topic comes up.
- **Older videos:** when a new one is public, add its link to the
  descriptions of the older ones on the same topic.

## Shorts

A Short is an upright or square video of up to three minutes. Aim for 15 to
60 seconds and one lesson.

- The first frame has the problem or the result, spoken and written. No
  introduction.
- Large captions, and nothing important at the very top or the bottom, where
  the buttons and the title are.
- No mark of another app on the picture.
- One clear lesson. Say the topic aloud.
- Choose the long video as its **related video**. That puts a link into the
  Short that people can tap.

## The video's own beginning

You can't change a finished video, but you can say what you see. Put it in
`open_points` when it matters:

| Moment | What it should do |
|---|---|
| first 3 seconds | name the problem or the result |
| first 10 seconds | show why it's worth staying |
| first 30 seconds | give the first useful thing |
| the end | lead to one next video |

Weak: "Hello everyone, welcome back to my channel. If you're new here, please
subscribe." Strong: "If you're looking for a fully funded PhD, I'm going to
show you three places to search, and how to check what the money covers."

For the **next** video, use this before the script is approved, together
with the search words and a first title.

## When it is public

The posts file lists this for the user: look at it on a phone, pin the
comment, answer real questions, write the community post, link the new video
from older ones, and look at the numbers after 24 hours, 72 hours and 7 days.
What the numbers mean: [plan-and-review.md](plan-and-review.md#what-the-numbers-say).

## What YouTube itself says

Read on 2026-12-27. Look again every three months, because limits change.

| Fact | Source |
|---|---|
| Title up to 100 characters, description up to 5,000, tags 500 in all; no `<` or `>` | [API: videos](https://developers.google.com/youtube/v3/docs/videos) |
| Tags play a minimal role, except for words that are often misspelled; title, thumbnail and description matter more | [Tags](https://support.google.com/youtube/answer/146402) |
| Chapters: the first at 00:00, at least three, in order, 10 seconds or longer each | [Chapters](https://support.google.com/youtube/answer/9884579) |
| Up to three hashtags show by the title; with more than 60, all are ignored; unrelated ones are not allowed | [Hashtags](https://support.google.com/youtube/answer/6390658) |
| Realistic content made with AI has to be declared, for example a real person who seems to say something they didn't say. The creator's own cloned voice for a voice-over is named as an exception. Avatars aren't named | [Altered or synthetic content](https://support.google.com/youtube/answer/14328491) |
| End screens: the last 5 to 20 seconds, videos of 25 seconds or more, up to four elements | [End screens](https://support.google.com/youtube/answer/6388789) |
| Shorts: up to three minutes, square or upright | [Three-minute Shorts](https://support.google.com/youtube/answer/15424877) |
| A thumbnail can have up to 50 MB from a computer and 2 MB from a phone; 3840 × 2160 is best, 640 wide the least | [Thumbnails](https://support.google.com/youtube/answer/72431) |
| Posts can be a poll, quiz, picture, text or video. A channel made for kids can't write them | [Posts](https://support.google.com/youtube/answer/9409631) |
| Time between uploads doesn't go together with growth; the hour of publishing isn't known to matter in the long run; the channel's country isn't used for recommendations | [Performance questions](https://support.google.com/youtube/answer/141805) |

YouTube has not said that file names help. Clear names are for the user.
