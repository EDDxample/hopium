# Hopium
EDD speedrunning Deltarune's modding scene to translate chapter 5 to Spanish.

Also a test for an internal LLM translation tool I developed for **Hundred Line: Last Defense Academy**.

No, I don't expect this to be of the same quality as dedicated fan groups and I don't plan on uploading any binaries of this project. Take this as a small fun private project.
(shoutout to [DeltaESP](https://deltaesp.site/home). I cannot wait to play an actual, human, localization work <3)

## Notes
Each chapter includes:
- `lang/lang_ja.json` with texts: `{"id": "value"}`
- `data.win` binaries (Game Maker Studio assets, including sprites, code, fonts, and english dialogues)

Delivery:
- You probably shouldn't distribute the patched `data.win`, as the ratio of game stuff to modded stuff is just too big.
- Creating an installer is probably where most of the time will be spent, so I'll just mod my game for now.
- There may also be some textures that need to be updated (like with Tenna's special words in ch3, I really hope to not have to touch them).
- In fact, if I ever need to update fonts, I'll probably use the ones from a chapter 4 patch or something.
- I know there are some mods (deltranslate) that simplify the patching process by loading external assets dynamically, but I'm not sure if they work for chapter 5 yet, so I'm going to hard-mod this thing for now.

## Tools
- [UndertaleModTool](https://github.com/UnderminersTeam/UndertaleModTool): `data.win` inspector (are you telling me there's no better tool from Game Maker Studio itself??)
- [Deltranslate Project](https://gamejolt.com/games/deltranslate-project/979712): web says chapters 3-4, so I'm not sure if it's general enough to work with chapter 5 as well.
- [ExportEnLangBetter.csx](https://gist.github.com/nthung-2k5/66ce083b8f6734900fb4664cf6fe27c1) UndertaleModTool script that extracts a `lang_en.json` out of the `data.win` + `lang_ja.json`, and patches the `data.win` so that it loads the game from the json file.

## Translation process

### Requirements:
```
<deltarune data folder>/
    chapter5/
        data.win
        lang/
            lang_ja.json
    
    # this one is for my particular use case, where I used a previous spanish patch to extract the fonts I needed
    chapter4/
        data.win
```

### Steps
- You may want to keep a copy of the `data.win`, as the next script modifies it.
- Use ExportEnLangBetter script to extract a `lang_en.json` file out of the `data.win` (it asks me to patch it as well, I did so and ignored this copy).
- Use ExtractAllStringsJSON script to extract strings from the `data.win` (I stored them at `strings.json`).
- The python script will then use both files to create `strings.cache.json` and `strings.translated.json`.
- Use ImportAllStringsJSON script to patch the `data.win` file.

At this point you have the texts you wanted in the game, but if any special character is used, the game wont render properly.
That's why I:
- Patched a previous version of the game with a Chapter 4 Spanish patch
- Used the ExtractFonts script on that chapter's `data.win` to get the fonts already fixed by DeltaESP (sorry <3)
- Loaded my chapter 5 `data.win` and used ImportFonts (they don't seem to change between chapters).


## Final notes
The script worked!

I ended up with a fully translated chapter 5 and I'm slowly playing it and having fun with the translation errors (mostly translations that lacked the context like single words in UI strings, puns and so on).

