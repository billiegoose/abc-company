"""Visibly distinct, independently renderable RDC1 qualification scene."""


def alternate_scene():
    palette = ['#071b20', '#12434b', '#18bbaa', '#e2fff9', '#dd9842'] + ['#000000']*59
    return dict(width=1920, height=1080, palette=palette, paletteEvents=[],
        shapes=[
            dict(id=1,x=80,y=80,w=1760,h=180,layer=1,radius=[18,4,12,8]),
            dict(id=2,x=80,y=320,w=800,h=600,layer=2,radius=18),
            dict(id=3,x=960,y=320,w=880,h=280,layer=1,radius=[4,16,8,12]),
            dict(id=4,x=960,y=640,w=880,h=280,layer=4,radius=8),
        ], texts=[
            dict(id=5,x=120,y=125,w=1550,h=32,layer=3,buffer_ptr=1),
            dict(id=6,x=1000,y=400,w=700,h=32,layer=3,buffer_ptr=2),
            dict(id=7,x=1000,y=720,w=700,h=32,layer=3,buffer_ptr=3),
        ], textBuffers={'1':'ANANA / SCENE B', '2':'RDC1 LIVE RELOAD', '3':'PRESS CENTER TO SWITCH'})
