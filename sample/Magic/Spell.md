# Spell
Spells follow a given structure. They contain a header, a body and sometimes a footer. 

The [[Spell]] header contains the conditions required to casts a spell, and some information about it.
[[Spell]] headers follow the given structure:
    * Spell Name
    * Spell Level
    * *optional [[Ritual]] tag*
    * Casting time
    * Range
    * Components(Verbal, Somatic and/or Material)
    * Duration
    * *optional [[Concentration]] tag*
When a spell header has an optional tag it means that it has that requirement it is not present, then it is not required. 
    
Spells list who can cast a given spell under "Classes: spellcaster type", 
For example if a spell says "Classes: [[Druid]], [[Wizard]], [[Cleric]]" then those classes can cast that spell. 
Additionally spells can list specfic subclasses that can cast a spell as so "Classes:[[Druid]](Circle of Wildfire), [[Cleric]](Forge Domain), Wizard(Necromancy)" and so on.
