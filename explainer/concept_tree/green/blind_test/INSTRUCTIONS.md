# Blind test : which of these six pictures are real photographs?

Six pictures, A to F, 1280 x 720. Some are real photographs of forests, some are computer renders (Blender / Cycles). They
went through exactly the same camera finish (glare, vignette, lens softness, film grain), the same colour pipeline
(AgX tone mapping) and the same JPEG settings. Nothing is labelled.

For each picture write REAL or RENDER, and how sure you are (50-100 %). Please view each at full size on a normal
monitor, spend no more than a minute on each, and do not search for the sources. If you spot the tell, write it down:
the tells are the useful part.

How to read the result (the key is in KEY.md, keep it hidden until everyone has answered) :
* 3 of the 6 are real, 3 are renders. A tester who guesses gets 3 of 6 right on average ; one tester says almost nothing
  (6/6 right has p = 1/64 = 0.016, 5 or 6 right p = 0.11). Pool several testers.
* Pooled answers, exact binomial against chance (0.5) : 18 answers (3 testers) 13+ right p = 0.048 ; 30 answers (5 testers)
  20+ right p = 0.049 ; 60 answers (10 testers) 37+ right p = 0.046, 40+ right p = 0.0067.
* PASS = the pooled accuracy is not significantly above chance (p > 0.05) AND the renders are called 'real' about as often as
  the photographs are. FAIL = significantly above chance (20+/30 or 37+/60). The more testers the stricter the test : with
  10 testers anything above 60 % (36/60) is already a detectable tell. Ask the testers for their tell, it is the useful part.

Caveats, stated honestly (they make the test easier for the testers than a real viewing, not harder) : the 'photographs' are
panoramas stitched from several exposures (HDRI) viewed through a virtual camera, so they carry stitching softness and have
no sensor noise of their own (the grain is the same synthetic grain as on the renders) ; the render stills are single frames
without motion.
