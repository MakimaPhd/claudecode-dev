# -*- coding: utf-8 -*-
"""
Created on Mon Mar  7 09:22:23 2022

@author: Administrator
"""

#%% Import necessary packages
import torch
import numpy as np
import math
import scipy.sparse as sp
import torch.nn.functional as F
from torch_geometric.nn import GCNConv,GATv2Conv,SAGEConv
from torch_geometric.datasets import Planetoid
import scipy.io as scio
import torch.nn as nn
from scipy.io import savemat
import random
import matplotlib.pyplot as plt

from sklearn.model_selection import KFold


#%% My Dataset
SR = 0.6
mat_path  = '../RadioMap Generation/' + str(SR) + 'Norm_DK_Dataset.mat'
load_mat  = scio.loadmat(mat_path)
All_features  = load_mat['All_Features']
All_labels    = load_mat['All_Labels']
All_edges     = load_mat['All_edges']       # 后续跟进定义edges
MaxValue      = load_mat['MaxValue']
MinValue      = load_mat['MinValue']
TestMode      = 1                           # 是否保存模型. 0 or 1


np.random.seed(5)               # 影响划分顺序
BlockNums = All_features.shape[1]//10
Total_idx = np.arange(BlockNums)
np.random.shuffle(Total_idx)

All_features = torch.tensor(np.array(All_features), dtype=torch.float32)
All_labels   = torch.tensor(np.array(All_labels), dtype=torch.float32)

#%%
device        = 'cuda:1'

def set_random_seed(seed, deterministic=False):
    random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)
    if deterministic:
        torch.backends.cudnn.deterministic = True
        torch.backends.cudnn.benchmark = False

seed  = 3    # 1，2，3 and 4 respectively
set_random_seed(seed, deterministic=False)

#%%
idx_train = Total_idx[:math.floor(BlockNums*0.8)] 
idx_test  = Total_idx[math.ceil(BlockNums*0.8):BlockNums]    # 700个测试数据
# idx_test  = np.array([1,3,7,10,14,18,35,37])-1
# idx_train = np.setdiff1d(Total_idx, idx_test)

idx_expand_train=[]
for i in range(len(idx_train)):
    tmp              = np.arange(idx_train[i]*10,idx_train[i]*10+10)
    idx_expand_train = np.append(idx_expand_train,tmp)

idx_expand_test=[]
for i in range(len(idx_test)):
    tmp              = np.arange(idx_test[i]*10,idx_test[i]*10+10)
    idx_expand_test = np.append(idx_expand_test,tmp)

idx_train = idx_expand_train
idx_test  = idx_expand_test

idx_train = torch.LongTensor(idx_train)
idx_test  = torch.LongTensor(idx_test)


def adjust_learning_rate(optimizer, epoch, lr):
    """Sets the learning rate to the initial LR decayed by 10 every 2 epochs"""
    lr *= (0.1 ** (epoch // 15))
    for param_group in optimizer.param_groups:
        param_group['lr'] = lr
        
#%% Build Models
class GCN(torch.nn.Module):
    def __init__(self,feature, hidden, classes,heads=8):
        super(GCN, self).__init__()
        
        
        self.gat1 = GATv2Conv(feature, hidden, heads=heads)
        self.gat2 = GATv2Conv(hidden*heads, hidden//heads, heads=heads)
        self.gat3 = GATv2Conv(hidden, classes, heads=1)

        
    def forward(self, features, edges):

        features = self.gat1(features, edges)
        features = torch.tanh(features)
        # features = F.dropout(features, training=self.training)
        features = self.gat2(features, edges)
        features = torch.tanh(features)
        features = self.gat3(features, edges)
        features = features.squeeze()  
        return features

#%% Parameter Setup and Model Defination
hidden        = 400
Feature_num   = 1
num_epochs    = 45
learning_rate = 0.01

total_step    = len(idx_train)                               
model         = GCN(Feature_num, hidden,Feature_num).to(device)           # 每一个节点有 1个特征
optimizer     = torch.optim.Adam(model.parameters(),lr=learning_rate,weight_decay=5e-4)
                                                                          # 梯度优化算法
loss_func     = nn.MSELoss()                                              # edges 类型：int64

if TestMode == 1:
    num_epochs = 0
    net1 = torch.load('.\Building_LR0.010000_EPOCH45.pth')  # 直接加载模型
    model.load_state_dict(net1,False)
    
#%% Training
# 输入是不分Batch的，一次全放。每次更新一个图。只不过损失函数分集合。
loss_record    = np.array([])
TrainAcc_Line  = np.array([])
TestACC_Line   = np.array([])
TrainACC_EPOCH = np.array([])
TestACC_EPOCH  = np.array([])
Eval_Test_idx  = 0  

for epoch in range(num_epochs):
    for i in range(total_step):
        
        
        
        idxTrain = idx_train[i]
        features = All_features[:,idxTrain].to(device)
        labels   = All_labels[:,idxTrain].to(device)
        edges    = All_edges[idxTrain]
        edges    = torch.tensor(edges[0].astype(float),dtype=torch.long).to(device)
        
        model.train()
        optimizer.zero_grad()
        adjust_learning_rate(optimizer, epoch, learning_rate)  
        out       = model(features.unsqueeze(1), edges-1)      
        loss      = loss_func(out, labels.view(-1))        # 损失函数
        loss.backward()
        optimizer.step()
        
        
        # 测试一波
        model.eval()
        
        predTrain = model(torch.unsqueeze(All_features[:,idxTrain].to(device),1), edges-1)
        TrainAcc  = np.sqrt( np.sum(np.square(predTrain.cpu().detach().numpy()-All_labels[:,idxTrain].view(-1).numpy())) /len(np.nonzero(labels)) )*(MaxValue-MinValue)
        
        idxVal   = idx_test[Eval_Test_idx]
        edges    = All_edges[idxVal]
        edges    = torch.tensor(edges[0].astype(float),dtype=torch.long).to(device)
        pred     = model(torch.unsqueeze(All_features[:,idxVal],1).to(device), edges-1)
        
        TestAcc  = np.sqrt( np.sum(np.square(pred.cpu().detach().numpy()-All_labels[:,idxVal].numpy())) /len(np.nonzero(labels)) ) *(MaxValue-MinValue)          
        Eval_Test_idx = Eval_Test_idx + 1


        loss_record      = np.append(loss_record,loss.item())
        TrainAcc_Line    = np.append(TrainAcc_Line,TrainAcc)
        TestACC_Line     = np.append(TestACC_Line,TestAcc)
        TrainACC_EPOCH   = np.append(TrainACC_EPOCH,TrainAcc)
        TestACC_EPOCH    = np.append(TestACC_EPOCH,TestAcc)
        
        if Eval_Test_idx == len(idx_test):
            Eval_Test_idx = 0
            print ("Epoch [{}/{}], Step [{}/{}] Loss: {:.4f} Train ACC: {} Mean Test ACC:{}"
                   .format(epoch+1, num_epochs, i+1, total_step, loss.item(),\
                           np.mean(TrainAcc),np.mean(TestACC_EPOCH)))
            TrainACC_EPOCH = np.array([])
            TestACC_EPOCH = np.array([])
            
        
            
#%% Test
model.eval()

pred = np.zeros((All_features.shape[0],len(idx_test)))
for i in range(len(idx_test)):
    # 在这里根据索引，从All_features, All_labels和All_edges中取出
    features = All_features[:,idx_test[i]].to(device)
    labels   = All_labels[:,idx_test[i]].to(device)
    edges    = All_edges[idx_test[i]]
    edges    = torch.tensor(edges[0].astype(float),dtype=torch.long).to(device)
    
    pred_temp = model(features.unsqueeze(1), edges-1)
    pred[:,i] = pred_temp.cpu().detach().numpy()

savemat(str(SR)+"_Test_GNN_Result.mat", {'Result':pred,'TrainAcc_Line':TrainAcc_Line,'TestACC_Line':TestACC_Line,\
                           'idx_train':idx_train.numpy(),'idx_test':idx_test.numpy(),'loss':loss_record} )
    
pred = np.zeros((All_features.shape[0],len(idx_train)))
for i in range(len(idx_train)):
    # 在这里根据索引，从All_features, All_labels和All_edges中取出
    features = All_features[:,idx_train[i]].to(device)
    labels   = All_labels[:,idx_train[i]].to(device)
    edges    = All_edges[idx_train[i]]
    edges    = torch.tensor(edges[0].astype(float),dtype=torch.long).to(device)
    
    pred_temp = model(features.unsqueeze(1), edges-1)
    pred[:,i] = pred_temp.cpu().detach().numpy()

savemat(str(SR)+"_Train_GNN_Result.mat", {'Result':pred,'TrainAcc_Line':TrainAcc_Line,'TestACC_Line':TestACC_Line,\
                           'idx_train':idx_train.numpy(),'idx_test':idx_test.numpy()} )
if TestMode ==0:
    torch.save(model.state_dict(),'./Building_LR%f_EPOCH%d.pth' %(learning_rate,num_epochs) )
#%%
plt.figure(1)
plt.plot(loss_record)
plt.xlabel('iterations')
plt.ylabel('Loss')
plt.title('Loss')

plt.figure(2)
plt.plot(TestACC_Line)
plt.plot(TrainAcc_Line)

plt.xlabel('iterations')
plt.ylabel('Accuracy')
plt.title('Accuracy')


