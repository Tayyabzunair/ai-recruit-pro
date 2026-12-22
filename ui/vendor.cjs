const fs = require('fs');
for (const [source, dest] of Object.entries({
 'lucide/dist/umd/lucide.min.js':'icons.js',
 '@fontsource-variable/inter/files/inter-latin-wght-normal.woff2':'inter.woff2'
})) fs.copyFileSync('node_modules/'+source,'app/assets/'+dest)
const licenses = ['lucide','@fontsource-variable/inter','tailwindcss'].map(name=>{
 const dir = 'node_modules/'+name+'/';
 const file = fs.readdirSync(dir).find(x=>/^license/i.test(x));
 return name+'\n'+fs.readFileSync(dir+file,'utf8');
})
fs.writeFileSync('app/assets/licenses.txt',licenses.join('\n'))
