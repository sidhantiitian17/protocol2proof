import test from 'node:test';
import assert from 'node:assert/strict';
import {changeText} from '../draft-impact.js';
test('unchanged and unknown protocol facts are not removals',()=>{
 assert.equal(changeText({change:'unchanged'}),'Unchanged.');
 assert.doesNotMatch(changeText({change:'later'}),/Removed/);
 assert.equal(changeText({change:'modified',aspect:'value',before:'a',after:'b'}),'Value: “a” became “b”');
});
