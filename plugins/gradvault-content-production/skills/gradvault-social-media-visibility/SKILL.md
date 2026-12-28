---
name: gradvault-social-media-visibility
description: Makes TheGradVault's finished videos, pictures and documents easy to find and ready to post. It runs by itself as the last step of gradvault-content-production and gradvault-video-production. It finds the words people search for, writes the title, description, chapters, tags, hashtags and the comment to pin, draws the thumbnail, and writes a separate post for each social page. From a finished video it also cuts upright clips and draws slides to swipe and questions, in one folder for each page, topic and post. Every text is checked against what the item says and against each page's limits. It only prepares, and never publishes, uploads, schedules, comments or logs in. Use when a TheGradVault video, picture or set of documents has just been finished, when the user asks for a title, thumbnail, description, tags, hashtags, posts, clips, reels, carousels or polls for one, wants content for their social pages or more people to find TheGradVault, or asks why a video gets few views.
argument-hint: "[item, file or \"due\"], e.g. Lesson 05 | Finished pictures/CV before and after.png | due"
hooks:
  PreToolUse:
    - matcher: "^mcp__.*[Hh][Ee][Yy][Gg][Ee][Nn]"
      hooks:
        - type: command
          command: 'd="${CLAUDE_SKILL_DIR}/../gradvault-content-production"; [ -f "$d/scripts/hooks/heygen_guard.py" ] || d="${CLAUDE_PLUGIN_ROOT}/skills/gradvault-content-production"; [ -f "$d/scripts/hooks/heygen_guard.py" ] || d="$HOME/.claude/skills/gradvault-content-production"; command -v python3 >/dev/null 2>&1 || { echo "TheGradVault guard: python3 not found, so HeyGen calls are refused" >&2; exit 2; }; python3 "$d/scripts/hooks/heygen_guard.py" --host || { echo "TheGradVault guard failed, so this HeyGen call is refused" >&2; exit 2; }'
  Stop:
    - hooks:
        - type: command
          command: 'd="${CLAUDE_SKILL_DIR}/../gradvault-content-production"; [ -f "$d/scripts/hooks/visibility_due.py" ] || d="${CLAUDE_PLUGIN_ROOT}/skills/gradvault-content-production"; [ -f "$d/scripts/hooks/visibility_due.py" ] || d="$HOME/.claude/skills/gradvault-content-production"; python3 "$d/scripts/hooks/visibility_due.py" 2>/dev/null || true'
          timeout: 40
---

# TheGradVault social media visibility

Apply the [shared teaching and editorial guide](../gradvault-content-production/references/teaching.md) to all outputs and user reports.

Helps strangers find something that is already finished: a video, a short
video, a picture, or the documents of a lesson. Each one gets a
**visibility pack**: the words people search for, a title and two others to
choose from, a thumbnail and an upright picture, a description with
chapters, tags and hashtags, a comment to pin, the parts to cut into clips,
one post written for each social page, alt texts, and the settings to
choose. It is the creator's own visibility checklist, turned into steps and
checks. For a wide video it then fills
[folders to post from](references/social-folders.md): upright clips, slides
to swipe, a question and the texts, one folder for each page, topic and
post. It changes nothing that is finished, and it never publishes.

## It runs by itself

**Nobody has to ask for a pack.** This step follows every finished video,
picture and set of documents. So don't ask "shall I also write the title and
the posts?". Make the pack in the same turn, right after the item is
finished.

| What is finished | What its pack holds |
|---|---|
| a wide video | thumbnail, upright picture, every YouTube text and setting, parts to cut into clips, posts. Then the folders to post from, when `[visibility.social.pages]` names pages |
| an upright or square video | cover, title and description for a Short, posts |
| a picture, or a set that belongs together | alt texts and posts |
| the documents, slides and quizzes of one lesson | one pack for all of them: page title and description, a clear name and a use for each file, one picture, posts |

You notice a finished item in four ways:

- The command that finished it prints `NEXT, without being asked:` and what
  to run.
- `gv.py visibility due` lists what still waits. `gv.py status` and
  `gv.py qa run` say so too.
- A hook asks once, before the turn ends, when something was left.
- You made it yourself without one of these commands, such as a picture for
  a post. Save it in a folder named in `[visibility]` (`folder` or
  `folders`), under a name that says what it shows, with its lesson's number
  at the beginning. Then the list knows it.

**Wait** while the item isn't final: a review cut, a video that still has to
get its captions or logo, a file that failed its checks, or a lesson whose
other documents are still being built. Say in one sentence that the pack
follows.

**Make none** when `visibility.automatic` is false (then only on request),
when the name is in `visibility.leave`, for anything internal (an answer
key, a report, a preview), or when the user doesn't want one:
`gv.py visibility skip "<item>" --note "<their words>"`.

## Hard rules

1. **Prepare, never publish.** No upload, post, scheduled post, comment,
   message, deletion, login or change of an account's settings, with any
   tool, even when one is connected. Publishing is a separate job. It needs
   the user's own yes to the exact item, the page and who can see it.
2. **Say only what the item says.** Every claim, number, name, example and
   story in a title, picture, description or post comes from the video, the
   lesson or the document. Never invent an experience, a result, a student
   or a quote. "I" is only for what the creator says about themselves there.
3. **The title and the picture make a promise the item keeps.** Write the
   promise down first. A click that leads to a disappointed viewer hurts
   the next video too.
4. **Say that the presenter is an AI avatar**, in the description and in
   the settings, whenever one is seen. Viewers have a right to know.
5. **Change nothing that is finished.** Not the video, not a document.
   Leave alone what the user wrote or changed by hand, and every name in
   `visibility.leave`. `--force` needs their yes; it keeps a copy.
6. **Nothing private.** No email address, phone number, private invite
   link, grade, or detail about a student. Only general phrases, such as
   "statement of purpose example", may go to a search service. Never send
   it a script, a name or anything else about the project.
7. **No tricks.** Nothing from
   [the list of things to avoid](references/plan-and-review.md#what-to-avoid),
   such as unrelated hashtags, bought views or begging for likes.
8. **Promise no reach.** Say what a step is for, never what it will bring.
   Views, clicks and search volumes come from the user's own statistics or
   stay out.
9. **The user's decisions win.** A title they chose stays. What only they
   can answer goes to `open_points` and into your report. Go on with
   everything else.

## Files

Everything is in the folder this SKILL.md is in (`<skill>` below), except
the engine, which it shares with gradvault-content-production. `gv.py` below
means `python3 <skill>/../gradvault-content-production/scripts/gv.py`.

- [references/pack.md](references/pack.md): every field of a pack, with
  limits and examples. Read it before you write one.
- [references/youtube.md](references/youtube.md): what decides on YouTube,
  and how to write each part. Read it for a video.
- [references/other-networks.md](references/other-networks.md): the shape of
  a post on each page. Read the pages named in `visibility.networks`.
- [references/social-folders.md](references/social-folders.md): the folders
  to post from: their plan, the clips, the slides and the question. Read it
  before you write such a plan.
- [references/accounts.md](references/accounts.md): settings of the accounts
  themselves, which only the user can change, and each page's rules for AI
  content. For the first pack, and when few people see anything.
- [references/plan-and-review.md](references/plan-and-review.md): how often
  to post, what to look at afterwards, what to avoid. When the user asks for
  a plan, or why something is not working.
- `scripts/search_words.py`: what people type into YouTube. It refuses the
  brand's name and anything that looks private.

It reads `gradvault.toml` (`[brand]`, `[visibility]`), the item, its
captions and its lesson, and `brand-profile.md` and `voice.md` in the
workspace when they exist. It writes only in the workspace:

```text
visibility/<item>.json              the pack: the one place to change a text
<folder>/<name> - thumbnail.jpg     and the other pictures and texts, beside the item
reports/visibility/<item>/look.jpg  the pictures it drew on one page, for you to look at
visibility/social/<item>.json       the plan of the folders to post from
Social media/<page>/<topic>/<post>/ what the user uploads and pastes (visibility.social.folder)
reports/social/<item>/              the clips, and sheets of them for you to look at
```

`<folder>` is the folder the item already lies in when that is one of the
folders in `[visibility]`. Otherwise it is `visibility.folder`, and a copy of
the video or picture goes there under its clear name.

## Steps

### 1. Start

`gv.py visibility due`, then `gv.py visibility new "<item>"`. It writes the
pack with everything that is already known, and prints where the words are
that are spoken, which lesson it comes from and where the presenter's clip
is. Several items: finish one before you start the next.

An item in the state `earlier` has its texts from before, or it was finished
before `visibility.since`. It gets a pack only when the user asks. Then
build with `--missing`, which adds what isn't there and leaves the rest.

### 2. Take it in

Read everything that is said: the captions and the lesson, or the documents.
Look at the item itself: frames of a video
(`python3 <skill>/../gradvault-video-production/scripts/frames.py sheet <video> --out <a temporary folder>`),
the picture, or the first page of each document. Then write the `promise`:
one sentence that says what somebody can do afterwards.

Read the first 30 seconds of a video twice. If it opens with a greeting or
a long introduction, put that in `open_points`. The video stays as it is.

### 3. Find the search words

Think of up to six ways somebody with this problem would type it, before
they know the right terms. Then ask YouTube:

`python3 <skill>/scripts/search_words.py "<phrase>" "<phrase>" …`

Take the phrase that people type **and** that this item answers completely.
For a small channel a narrow question beats a broad topic. Put the others in
`search.also`, and where and when you looked in `search.checked`. Without a
connection, use the lesson's own words and say there that you couldn't look.

### 4. Write

Follow [pack.md](references/pack.md), and for each page
[youtube.md](references/youtube.md) or
[other-networks.md](references/other-networks.md).

- Write for one person who has the problem and doesn't know TheGradVault.
- Start with the problem or the result, never with a greeting.
- Each post stands alone, and each page gets its own: another example,
  another question, another shape. The same words on every page is an error.
- Keep the creator's way of speaking. Plain words, short sentences.
- A page that doesn't suit the item gets
  `{"not_this_time": "<why>"}`. That is better than a weak post.

### 5. Choose the picture

Not for an item that is a picture itself. For all others: two to five words
that add something to the title, one object, and the presenter when there is
one. `gv.py visibility stills "<item>"` makes a sheet of the presenter's clip
with the second in each corner. Pick open eyes and a face that fits the
words. Put that second in `picture.person.at`. The objects to choose from are
in [pack.md](references/pack.md#the-picture).

### 6. Check and build

1. `gv.py visibility check "<item>"`. Fix every ERROR. Follow each WARN, or
   be able to say why not.
2. `gv.py visibility build "<item>"`. It draws the pictures on this
   computer and writes the texts. No picture service is called. If a file is
   in the way that this tool didn't make, it writes nothing and tells you.

### 7. Look at it, read it

Open `look.jpg`. Can you read the words on the small copies at the bottom?
Is there one thing to look at first? Is the face whole, and do title and
picture say two different things? An item that is a picture has no
`look.jpg`: open the picture itself, about 360 pixels wide. Then read the
texts once as a stranger who sees only this page. Change the pack, not the
text files, and build again.

### 8. Fill the folders to post from

Only for a wide video, and only when `[visibility.social.pages]` names pages.
The last line of `visibility build` says so. Follow
[social-folders.md](references/social-folders.md): `gv.py social new`,
`scenes`, write the plan, `check`, `build`. Cutting the clips takes minutes,
so do it in the background, and look at every clip, slide and cover
afterwards.

## When it is public

When the user says it is online and gives you the address, put it in `link`,
in `watch_next.url` of the video before it, and build again: every
`[link to the video]` becomes the address. In the plan of its folders set
`link` and `public`, and build those again, too. Record what they posted:
`gv.py deliverables published <id> --where "<page>" --note "<their words>"`
(for something `gv.py` built). Offer to look at the numbers with them after
7 days ([plan-and-review.md](references/plan-and-review.md)).

## Verify

- `gv.py visibility check` ends with 0 errors, and `gv.py visibility due`
  no longer lists the item.
- You looked at `look.jpg`, and you read every text once after the last
  build.
- Every number and claim is in the item. The check compares numbers. Names,
  claims and tone are yours to check.
- `gv.py social list` shows the video as `ready`, when it gets folders, and
  you looked at each clip after the last build.
- The finished video, picture or documents are unchanged, and nothing was
  published.

## Hand-off

Report the pack together with the item it belongs to, in a few lines:

- the title you chose and the two others, and the thumbnail as a link;
- where the texts lie, and for which pages there are posts;
- the folders to post from: where they are, what to post first, and what has
  to wait, with the reason;
- what the user still has to do by hand (upload, settings, posting, the label
  for AI content), and what only they can answer (`open_points`; `build`
  prints them again);
- anything you couldn't check, such as search words without a connection or
  texts in a language that needs a fluent reader;
- that nothing was published.

It cuts clips only for the folders to post from. Without them the pack says
where to cut, and cutting is the user's step.
