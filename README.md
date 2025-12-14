# SKE-Radium

Tools to work with scene.radium files typically used in modern Pinball machines.

Written in about 3 days, with some refactors later. Still a lot of garbage.
In desperate need of refactor / rewrite.

Please learn from my mistakes.

The radium decoder has started as a blackbox RE effort, but was later based on the decompilation of the game binary.
In a rewrite, this should follow the original JSON format more closely *or* it should be its own format to avoid data duplication.
For example, I think it would make more sense to collect all objects at the start (maybe this is what `Dictionary` is for?).

The radium player started out as a player for Spine weightedmesh skins, without realizing what "Spine"  actually is.
The radium portion has been added later and is mostly blackbox RE with minor exceptions.
In a rewrite, this should be based on the Radium API that games actually use.