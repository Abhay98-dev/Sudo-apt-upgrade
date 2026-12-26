import react from '@vitejs/plugin-react'
import tailwind from '@tailwindcss/vite'
import {defineConfig} from 'vite'
export default defineConfig({
 plugins:[react(),tailwind()],
 build:{rollupOptions:{output:{manualChunks(id){
   if(id.includes('node_modules/@supabase/'))return 'supabase'
   if(/node_modules\/(react-dom|react|scheduler)\//.test(id))return 'react'
 }}}}
})
