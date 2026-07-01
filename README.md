# Hopium
EDD speedruning Deltarune modding scene to translate chapter 5 to Spanish.

Also a test for an internal LLM translation tool I developed for **Hundred Line: Last Defense Academy**.

No, I don't expect this to be of the same quality as dedicated fan groups. Take this as a small fun private project.

## Notes
Each chapter includes:
- lang .json with texts: `{"id": "value"}`
- `data.win` binaries (Game Maker Studio assets, including sprites, code, music, and english dialogues)


Delivery:
- You probably shouldn't distribute the patched `data.win`, as the ratio of game stuff to modded stuff is just too big.
- Creating an installer is probably where most of the time will be spent, so I'll just mod my game for now.
- There may also be some textures that need to be updated (like with Tenna's special words in ch3, I really hope to not have to touch them)


## Translation process
- Extract strings from `data.win`.
- As this doesn't separate dialgue strings from other constants, fillter them based on some regexes to recreate `{"id": "value"}`.
- Send batches of these to the LLM translation tool.
- Patch the `data.win` back with the new texts.

I know there are some mods (deltranslate) that simplify the patching process by loading external assets dynamically, but I'm not sure if they work for chapter 5, so I'm going to hard-mod this thing for now.


## Tools
- [UndertaleModTool](https://github.com/UnderminersTeam/UndertaleModTool): `data.win` inspector (are you telling me there's no better tool from Game Maker Studio itself??)
- [Deltranslate Project](https://gamejolt.com/games/deltranslate-project/979712): web says chapters 3-4, so I'm not sure if it's general enough to work with chapter 5 as well.
- [ExportEnLangBetter.csx](https://gist.github.com/nthung-2k5/66ce083b8f6734900fb4664cf6fe27c1) UndertaleModTool script that extracts a `lang_en.json` out of the `data.win` + `lang_jp.json`, and patches the `data.win` so that it loads the game from the json file.
