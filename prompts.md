Gemini 4 Neon medium
--------------------

Could you find a database containing MIDI of all of JS Bach's compositions, then write a script to analyze every composition for Bach spelling his own name? In German musical notation, B stands for B♭ (B-flat) and H stands for B♮ (B-natural), which allowed Johann Sebastian Bach to turn his last name into a four-note melody: B♭ – A – C – B♮ https://en.wikipedia.org/wiki/BACH_motif

This script should also analyze if the motif is written in the shape of a cross, and if the motif is located near or on top of the golden ratio point of the work with respect to the number of bars or some other measurement.

There may even becompositions where Bach spells his name twice, with one forming a larger cross over the other forming a smaller cross. The script should take this into account, too.

--------------------

Very cool, thanks! Could you git init, gh create, and push ? Please gitignore the irrelevant files pulled in by the scripts, and add a short readme about the repo.

I give you permission to `gh repo create jbaylies/Bach_Motif_Exploration --public --source=. --push`

Also, please create a static site on a gh-pages branch that allows humans to easily explore the results.

It would be very cool if the gh-pages branch could somehow display portions of the sheet music, perhaps using https://www.vexflow.com/ ? Or a different framework of your choosing. I'm not sure if the MIDI would translate perfectly to vexflow, but it may be good enough.

--------------------

Ahh, I think the MIDI causes issues in this analysis because it does not tell you where the repeats are, which makes it seem like the pieces have more bars than they really do. Is that the case? Could you propose a solution?

--------------------

Let's go straight to Option 3

--------------------

Are the Goldberg Variations in the dataset? were there no Bach motifs detected in the Goldberg Variations?

--------------------

I've found some of my old notes from undergrad. In Goldberg Variation 30, Quodlibet, in bar 11 (not counting repeats) There is a cross spanning bass clef and trebel clef, which uses a A sharp instead of a B flat, and spells Bach backwards. Could you check this?

--------------------

Yes, please add a grand-staff / cross-voice cruciform detector! I am going to continue digging through my undergrad notes and will report back.

--------------------

Excellent, thanks! I have found the paper I wrote about this in 2011, and have added it as a series of jpgs here /Users/jbaylies/Desktop/Bach_Phi_exploration/undergrad_paper_2011 It includes my teacher's cursive notes, which are not necessary to parse. You may use OpenDataLoader Hybrid to process it before reading, which I believe is already installed on this machine. do not commit this paper to the repo yet.

--------------------

Yes, generalize detect_grand_staff_crosses() to fix all three, and re-run & update the gh-pages site, thanks!

--------------------

That's pretty cool that my 2011 paper has the Closest Grand-Staff Cross to Φ in the Entire Corpus, especially considering I chose the work at random, by picking it off the shelf in the library!

--------------------