import {serveFunctions} from '../../system/sandbox-endpoint';
import {decodeFont} from '../../../../font/src/rfv2';
import {layoutText} from 'anana:typography';
import * as view from './views/editor/functions';
import type {Document} from './functions';
import type {Presentation} from 'anana:presentation';
serveFunctions({initialState:view.initialState,reconcile:view.reconcile,captureCheckpoint:view.captureCheckpoint,restoreCheckpoint:view.restoreCheckpoint,replace:view.replace,erase:view.erase,afterEdit:view.afterEdit,move:view.move,reveal:view.reveal,offsetAt:view.offsetAt,selectedText:view.selectedText,selectAll:view.selectAll,setCaret:view.setCaret,scroll:view.scroll,selectWord:view.selectWord,selectLine:view.selectLine,
  render(doc:Document,state:view.EditorState,presentation:Omit<Presentation,'font'>,fontBytes:Uint8Array,layout:ReturnType<typeof layoutText>){return view.render(doc,state,{...presentation,font:decodeFont(fontBytes,32)},layout);}
});
