import test from 'node:test';import assert from 'node:assert/strict';import {readFile} from 'node:fs/promises';
import {stepText,headline} from '../draft-ai.js';import {modelNote} from '../draft-ask.js';
test('progress says what was saved and refused',()=>{assert.equal(stepText({name:'Map',done:1,total:3,saved:4,refused:['x']}),'Map: 1 of 3 batches, 4 suggestions saved, 1 refused by checks');assert.equal(stepText({name:'Map',done:0,total:0,saved:0,refused:[]}),'Map: nothing to do')});
test('a problem is shown with the state',()=>assert.match(headline({state:'partial',problem:'No quota.'}),/Run it again.*No quota/));
test('the page says when text leaves the device',()=>assert.match(modelNote({mode:'ai',model:'m',host:'OpenAI'}),/sent to OpenAI/));
test('model text is never parsed as HTML',async()=>assert.doesNotMatch(await readFile(new URL('../draft-ai.js',import.meta.url),'utf8'),/innerHTML|insertAdjacentHTML/));
