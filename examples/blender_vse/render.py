import bpy,sys
from pathlib import Path
root=Path(sys.argv[sys.argv.index('--')+1])
for case in ('good','bad'):
 s=bpy.context.scene
 s.sequence_editor_clear()
 q=s.sequence_editor_create()
 s.frame_start=1; s.frame_end=12
 s.render.resolution_x=180; s.render.resolution_y=320; s.render.resolution_percentage=100
 s.render.fps=60
 s.render.image_settings.file_format='PNG'; s.render.image_settings.color_mode='RGBA'; s.render.image_settings.color_depth='8'
 s.render.film_transparent=True
 s.render.use_sequencer=True
 s.render.filepath=str(root/case/'frame_')
 def title(name,start,end,y):
  t=q.sequences.new_effect(name=name,type='TEXT',channel=1,frame_start=start,frame_end=end)
  t.text='Stay curious';t.font_size=22;t.location=(0.5,y);t.blend_type='ALPHA_OVER'
  t.use_shadow=False
  return t
 if case=='good': title('caption',1,13,0.5)
 else:
  title('caption before gap',1,5,0.5)
  title('caption outside safe',7,13,0.12)
 bpy.ops.render.render(animation=True)
