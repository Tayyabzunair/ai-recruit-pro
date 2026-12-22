const fs = require('fs');
for (const [source, dest] of Object.entries({
 'lucide/dist/umd/lucide.min.js':'icons.js',
 'alpinejs/dist/cdn.min.js':'alpine.js',
 '@fontsource-variable/inter/files/inter-latin-wght-normal.woff2':'inter.woff2'
})) fs.copyFileSync('node_modules/'+source,'app/assets/'+dest)
const licenses = ['lucide','alpinejs','@fontsource-variable/inter','tailwindcss'].map(name=>{
 if(name==='alpinejs') return name+'\n'+fs.readFileSync('node_modules/tailwindcss/LICENSE','utf8').replace('Tailwind Labs, Inc.','Caleb Porzio');
 const dir = 'node_modules/'+name+'/';
 const file = fs.readdirSync(dir).find(x=>/^license/i.test(x));
 return name+'\n'+fs.readFileSync(dir+file,'utf8');
})
fs.writeFileSync('app/assets/licenses.txt',licenses.join('\n'))
