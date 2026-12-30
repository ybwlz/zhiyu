<template>
  <div class="table-container">
    <el-table :data="fileListData" border class="_el-table" >
      <el-table-column prop="type" :label="$t('主标题')" width="300" />
      <el-table-column prop="title" :label="$t('文章标题')" width="300" />
      <el-table-column prop="updated_at" :label="$t('更新时间')" width="220" />
      <el-table-column :label="$t('操作')" width="150">
        <template #default="scope">
          <el-button
              type="danger"
              :icon="Delete"
              size="small"
              @click="handleDelete(scope.row)"
              :disabled="delFileLoading"
          >
            {{ delFileLoading ? $t('操作中...') : $t('删除') }}
          </el-button>
        </template>
      </el-table-column>
    </el-table>
    <el-empty v-if="fileListData.length === 0" :description="$t('暂无文件')" />
  </div>


</template>

<script setup>
import { ref, onMounted } from 'vue';
import toast from '@/utils/toast.js'
import { confirmDialog } from '@/utils/confirm.js'
import {Delete} from "@element-plus/icons-vue";
import {useFileListStore} from "@/stores/fileList.js";
import {storeToRefs} from "pinia";
import api from "@/utils/api.js";
import { t as tr } from '@/i18n/index.js'

// 获取文件列表
const fileListStore = useFileListStore()
const { fileListData } = storeToRefs(fileListStore)

onMounted(() => {
  fileListStore.fetchDocs()
})

const delFileLoading = ref(false);
// 删除文件
const deleteFile = (fileId) => api.delete(`/docs/${fileId}`)
    .then((res) => {
    })
    .catch((err) => {
      toast.error(tr('文件删除失败'))
    })
    .finally(() => {
      delFileLoading.value = false;
    });

// 删除文件
const handleDelete = async (file) => {
  delFileLoading.value = true
  confirmDialog(
      tr('确定要删除文件 "{title}" 吗？', { title: file.title }),
      tr('警告'),
      {
        confirmButtonText: tr('确定'),
        cancelButtonText: tr('取消'),
        type: 'warning',
      }
  )
      .then(async () => {
        try {
          await deleteFile(file.id);
          toast.success(tr('文件删除成功'));
          fileListStore.fetchDocs()
        } catch (err) {
          delFileLoading.value = false;
          toast.error(tr('文件删除失败'));
        }
      })
      .catch(() => {
        delFileLoading.value = false;
        toast.info(tr('已取消删除'));
      });
};

</script>

<style scoped>


._el-table {
  margin-top: 20px;

  flex: 1;
  height: 100%;
}

.table-container {
  display: flex;
  flex: 1;
  padding: 20px;
}
</style>
