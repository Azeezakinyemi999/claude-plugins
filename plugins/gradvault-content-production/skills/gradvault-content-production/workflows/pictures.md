# Pictures for a post

Apply the [shared teaching and editorial guide](../references/teaching.md) to all outputs and user reports.

Goal: one picture, or a set to swipe through, that teaches one thing from an
approved lesson and can be read on a phone. The alt text and the posts come
afterwards, by themselves (step 5).

A thumbnail, a cover or the picture for a lesson's documents isn't made
here. The visibility step draws those.

## Before drawing

- The lesson has an approved version (`gv.py lesson show L-xx-yy`). Every
  word, number and example on the picture comes from it.
- **Search words first.** How does somebody with this problem ask? Look it up
  (`python3 <skill>/../gradvault-social-media-visibility/scripts/search_words.py "<phrase>" …`),
  so the picture can use those words.
- **Which page is it for?** If the user didn't say, take the upright size and
  the pages named in `[visibility]`, and say so.

| For | Size in pixels |
|---|---|
| a post on most pages | 1080 × 1350 upright, or 1080 × 1080 when the user wants a square |
| a story or a cover | 1080 × 1920, with nothing important in the top 14% and the lower 20%, where the buttons are |
| a pin | 1000 × 1500 |

## Steps

1. **One thing.** Write one sentence: what can somebody do after seeing it?
   Then the words for the picture: a headline of two to six words and, at
   most, four short lines. A before and after, or a plausible mistake beside
   the better way, often teaches more than a list of rules. If it needs more
   room, make a set: one step on each picture.
2. **Draw it on this computer.** Use the brand's colours and fonts
   (`[brand]`, `visibility.highlight`), the user's own photos, or screens they
   gave with example data. No picture service, no invented people. The parts
   that draw the thumbnails can be used here too, so everything looks like one
   family: `font`, `icon`, `thing` (a card with a list, a letter or a search
   box) and `framed` in `scripts/gvlib/visual.py`. Write the small script in a
   temporary folder, not in the skill, and run it with the Python that
   `gv.py doctor` names. The logo or the web address is small, in a corner.
   Test material keeps its mark on the picture.
3. **Look at it** in full size and about 360 pixels wide, as on a phone. Every
   word can be read, there is one thing to look at first, and nothing is lost
   when a grid shows only the middle. Then compare every word with the
   lesson.
4. **Save it** as PNG or JPG in the folder for pictures in `[visibility]`,
   under a name that says what it shows, with the lesson's number at the
   beginning as `visibility.name` has it:
   `Lesson 05 - Two dates, one deadline.png`. A set has the same name with a
   number at the end. The number tells the next step which lesson it belongs
   to.
5. **Visibility pack, without being asked.** `gv.py visibility due` lists the
   picture. Follow
   [gradvault-social-media-visibility](../../gradvault-social-media-visibility/SKILL.md):
   the alt text and one post for each page.

## Hand-off

The picture as a link, the one thing it teaches and the lesson it comes from,
where the texts lie, and what you couldn't check. Say that nothing was posted.
